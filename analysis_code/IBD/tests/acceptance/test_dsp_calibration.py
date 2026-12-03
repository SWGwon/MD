import hashlib

import numpy as np
import pytest

from ibd_analysis.contracts import CalibrationRef, ColumnBatch
from ibd_analysis.features import (
    SCALAR_LIMITS,
    CalibrationArtifact,
    CalibrationStore,
    FeatureBuilder,
    record_from_batch,
)
from ibd_analysis.features.calibration import CalibrationTimeScope
from ibd_analysis.io.raw import waveform_scalars
from ibd_analysis.selection import prepare_batch

from .support import acquisition, config, event, fixture


def test_signed_peak_gate_alias_and_peak_time_hand_values():
    wave = np.full((4, 1030), 1000, dtype=np.uint16)
    wave[0, 500] = 900
    wave[0, 490] = 1010  # inclusive -20ns: contributes -10
    wave[0, 519] = 1020  # last included sample: contributes -20
    wave[0, 520] = 1200  # exclusive +40ns: contributes nothing
    wave[1, 501] = 920
    wave[3, 600] = 0  # veto rail amplitude remains a valid observed tag
    result = waveform_scalars(wave, acquisition())
    np.testing.assert_array_equal(result["Charge"], [70, 80, 0, 1000])
    np.testing.assert_array_equal(result["ShortCharge"], result["Charge"])
    np.testing.assert_array_equal(result["PulseStart_T0"], [1000, 1002, 0, 1200])
    assert SCALAR_LIMITS["psd"].status == "unavailable"
    with pytest.raises(ValueError):
        config(psd_enabled=True)


def test_negative_nonfinite_and_alias_are_preserved_with_valid_veto():
    raw = fixture([event(0), event(800), event(1600)])
    columns = {k: v.copy() for k, v in raw.columns.items()}
    columns["Charge_CH0"][:] = [-5, np.inf, 8]
    columns["ShortCharge_CH0"][:] = [-5, np.inf, 0]  # last row alias corruption
    columns["Charge_CH2"][:] = np.nan
    columns["ShortCharge_CH2"][:] = np.nan
    columns["PulseHeight_CH2"][:] = 1000
    columns["PulseStart_T0_CH2"][:] = 1800  # outside main +/-100ns
    raw = ColumnBatch(raw.segment, 0, 3, columns)
    builder = FeatureBuilder(acquisition())
    built = builder.build_batch(raw, config())
    assert np.all(built.columns["energy_status"] == 1)
    assert np.all(built.columns["signal_ch2"] == 1)
    assert built.columns["Charge_CH0"][0] == -5
    assert np.isinf(built.columns["Charge_CH0"][1])
    assert built.columns["ShortCharge_CH0"][2] == 0
    for i in range(3):
        card = builder.build_record(record_from_batch(raw, i), config())
        assert card.veto_signals[0].state == "signal"
        assert card.energy.status == "invalid"
        assert card.channels[2].charge_adc_sample is None


def calibration(tmp_path, raw, **changes):
    a = CalibrationArtifact(
        calibration_id="S07 hand direct ADC to MeV",
        input_unit="ADC_sample",
        output_unit="calibrated_MeV",
        status="validated",
        acquisition=acquisition(),
        valid_segment_ids=(raw.segment.segment_id,),
        gain_context_id="S07 synthetic HV",
        hv_volts=(1200, 1200),
        gain=(None, None),
        gain_evidence="Synthetic direct calibration: no NPE conversion",
        termination_ohm=50,
        adc_divider="2^bits",
        coefficients=(0.25, 0.5),
        offset=1,
        coefficient_uncertainties=(0.01, 0.02),
        offset_uncertainty=0.1,
        fit_input_range=(12, 20),
        valid_output_range=(4, 9),
        fit_evidence="Hand arithmetic only, not a DAY4 calibration",
        uncertainty_method="synthetic coefficient uncertainty",
        validation_evidence="S07 synthetic fixture",
        valid_time_scopes=(
            CalibrationTimeScope(
                segment_id=raw.segment.segment_id,
                start_ns=800,
                stop_ns=1600,
                reason="S07 half-open calibration scope",
            ),
        ),
    ).validated_replace(**changes)
    path = tmp_path / "calibration.json"
    path.write_text(a.to_json())
    return a, CalibrationRef(
        artifact_path=str(path),
        artifact_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        evidence="S07 synthetic",
        **{
            k: getattr(a, k)
            for k in (
                "calibration_id",
                "input_unit",
                "output_unit",
                "status",
                "valid_segment_ids",
                "channels",
                "dsp",
            )
        },
    )


def selected(cfg, ref):
    return cfg.validated_replace(
        prompt=cfg.prompt.validated_replace(unit=ref.output_unit),
        delayed=cfg.delayed.validated_replace(unit=ref.output_unit),
        calibrations=(ref,),
        multiplicity=cfg.multiplicity.validated_replace(
            main_like_window=cfg.multiplicity.main_like_window.validated_replace(
                unit=ref.output_unit
            )
        ),
    )


def test_direct_calibration_arithmetic_scope_and_cut_reasons(tmp_path):
    raw = fixture(
        [
            event(0, q=16),
            event(800, q=12),
            event(808, q=16),
            event(816, q=24),
            event(824, q=16, main=False),
            event(1600, q=16),
        ]
    )
    _, ref = calibration(tmp_path, raw)
    cfg = selected(config(), ref)
    b = FeatureBuilder(
        acquisition(),
        calibrations=CalibrationStore(
            gain_context_ids={raw.segment.segment_id: "S07 synthetic HV"}
        ),
    )
    prepared = prepare_batch(raw, cfg, b, scalar_dependency_hash="b" * 64)
    np.testing.assert_array_equal(prepared.features.columns["energy_value"], [7, 5.5, 7, 10, 7, 7])
    np.testing.assert_array_equal(prepared.features.columns["energy_status"], [1, 0, 0, 1, 1, 1])
    np.testing.assert_array_equal(prepared.main_pass, [True, True, True, True, False, True])
    np.testing.assert_array_equal(
        prepared.calibration_pass, [False, True, True, False, True, False]
    )
    assert cfg.prompt.unit == "calibrated_MeV" and len(cfg.calibrations) == 1


@pytest.mark.parametrize(
    "change", ("window", "unit", "source_segment", "gain", "adc_range", "hash")
)
def test_calibration_mismatch_fails_closed(tmp_path, change):
    raw = fixture([event(0), event(800), event(1600)])
    item, ref = calibration(tmp_path, raw)
    if change == "window":
        data = item.model_dump(mode="json")
        data["dsp"]["gate_stop_ns"] = 200
        with pytest.raises(ValueError):
            CalibrationArtifact.model_validate(data)
        return
    if change == "unit":
        with pytest.raises(ValueError):
            config().validated_replace(
                prompt=config().prompt.validated_replace(unit="calibrated_MeV")
            )
        return
    if change == "source_segment":
        ref = ref.validated_replace(valid_segment_ids=("different source",))
    if change == "hash":
        ref = ref.validated_replace(artifact_sha256="0" * 64)
    acq = (
        acquisition().validated_replace(input_range_mvpp=500)
        if change == "adc_range"
        else acquisition()
    )
    context = "wrong HV" if change == "gain" else "S07 synthetic HV"
    builder = FeatureBuilder(
        acq, calibrations=CalibrationStore(gain_context_ids={raw.segment.segment_id: context})
    )
    with pytest.raises(ValueError):
        builder.build_batch(raw, selected(config(), ref))


def test_nominal_npe_cannot_be_promoted_to_mev(tmp_path):
    raw = fixture([event(0), event(800), event(1600)])
    _, ref = calibration(tmp_path, raw, output_unit="nominal_NPE", status="nominal_assumption")
    assert selected(config(), ref).prompt.unit == "nominal_NPE"
    with pytest.raises(ValueError):
        ref.validated_replace(output_unit="calibrated_MeV")
