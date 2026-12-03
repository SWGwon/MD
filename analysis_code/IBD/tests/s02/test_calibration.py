import hashlib

import numpy as np
import pytest

from ibd_analysis.contracts import CalibrationRef
from ibd_analysis.features import (
    CalibrationArtifact,
    CalibrationStore,
    FeatureBuilder,
    load_calibration,
)
from ibd_analysis.features.calibration import CalibrationTimeScope


def artifact(acquisition, segment_id, **changes):
    data = dict(
        calibration_id="synthetic-direct",
        input_unit="ADC_sample",
        output_unit="calibrated_MeV",
        status="validated",
        acquisition=acquisition,
        valid_segment_ids=(segment_id,),
        gain_context_id="synthetic-HV-v1",
        hv_volts=(1400, 1400),
        gain=(1e7, 1e7),
        gain_evidence="synthetic measured context",
        termination_ohm=50,
        adc_divider="2^bits",
        coefficients=(0.001, 0.002),
        coefficient_uncertainties=(0.00001, 0.00001),
        offset_uncertainty=0.01,
        fit_input_range=(0, 1e7),
        valid_output_range=(0, 1e7),
        fit_evidence="synthetic fit only",
        uncertainty_method="synthetic coefficient covariance",
        validation_evidence="synthetic independent verification",
    )
    return CalibrationArtifact(**(data | changes))


def write_ref(tmp_path, value):
    path = tmp_path / (value.calibration_id + ".json")
    path.write_text(value.to_json())
    return CalibrationRef(
        artifact_path=str(path),
        artifact_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        evidence="synthetic reference",
        **{
            k: getattr(value, k)
            for k in (
                "calibration_id",
                "input_unit",
                "output_unit",
                "status",
                "channels",
                "valid_segment_ids",
                "dsp",
            )
        },
    )


def selected(config, refs, unit="calibrated_MeV"):
    return config.validated_replace(
        prompt=config.prompt.validated_replace(unit=unit),
        delayed=config.delayed.validated_replace(unit=unit),
        calibrations=refs,
        multiplicity=config.multiplicity.validated_replace(
            main_like_window=config.multiplicity.main_like_window.validated_replace(unit=unit)
        ),
    )


def test_direct_adc_to_mev_without_npe(tmp_path, acquisition, batch, config):
    ref = write_ref(tmp_path, artifact(acquisition, batch.segment.segment_id))
    cfg = selected(config, (ref,))
    builder = FeatureBuilder(
        acquisition,
        calibrations=CalibrationStore(
            gain_context_ids={batch.segment.segment_id: "synthetic-HV-v1"}
        ),
    )
    result = builder.build_batch(batch, cfg)
    np.testing.assert_allclose(
        result.columns["energy_value"],
        0.001 * batch.columns["Charge_CH0"] + 0.002 * batch.columns["Charge_CH1"],
    )
    assert np.all(result.columns["energy_calibration_index"] == 0)
    assert load_calibration(ref).output_unit == "calibrated_MeV"


def test_validated_chain(tmp_path, acquisition, batch, config):
    first = write_ref(
        tmp_path,
        artifact(
            acquisition,
            batch.segment.segment_id,
            calibration_id="npe",
            output_unit="calibrated_NPE",
            coefficients=(0.1, 0.1),
        ),
    )
    last = write_ref(
        tmp_path,
        artifact(
            acquisition,
            batch.segment.segment_id,
            calibration_id="mev",
            input_unit="calibrated_NPE",
            coefficients=(0.01, 0.01),
        ),
    )
    output = FeatureBuilder(
        acquisition,
        calibrations=CalibrationStore(
            gain_context_ids={batch.segment.segment_id: "synthetic-HV-v1"}
        ),
    ).build_batch(batch, selected(config, (first, last)))
    np.testing.assert_allclose(
        output.columns["energy_value"],
        (batch.columns["Charge_CH0"] + batch.columns["Charge_CH1"]) * 0.001,
    )
    assert np.all(output.columns["energy_calibration_index"] == 1)


def test_nominal_distinct(tmp_path, acquisition, batch, config):
    ref = write_ref(
        tmp_path,
        artifact(
            acquisition,
            batch.segment.segment_id,
            output_unit="nominal_NPE",
            status="nominal_assumption",
        ),
    )
    cfg = selected(config, (ref,), "nominal_NPE")
    assert cfg.prompt.unit == "nominal_NPE"
    with pytest.raises(ValueError):
        ref.validated_replace(output_unit="calibrated_MeV")
    with pytest.raises(ValueError):
        selected(config, (ref,), "calibrated_MeV")


@pytest.mark.parametrize("mismatch", ["hash", "gain", "acquisition", "segment", "reference"])
def test_mismatch_rejected(tmp_path, acquisition, batch, config, mismatch):
    item = artifact(acquisition, batch.segment.segment_id)
    ref = write_ref(tmp_path, item)
    gain_id = "synthetic-HV-v1"
    if mismatch == "hash":
        ref = ref.validated_replace(artifact_sha256="f" * 64)
    elif mismatch == "gain":
        gain_id = "different-HV"
    elif mismatch == "acquisition":
        acquisition = acquisition.validated_replace(input_range_mvpp=500)
    elif mismatch == "segment":
        ref = ref.validated_replace(valid_segment_ids=("other-segment",))
    elif mismatch == "reference":
        ref = ref.validated_replace(calibration_id="different-id")
    builder = FeatureBuilder(
        acquisition,
        calibrations=CalibrationStore(gain_context_ids={batch.segment.segment_id: gain_id}),
    )
    with pytest.raises(ValueError):
        builder.build_batch(batch, selected(config, (ref,)))


def test_wrong_gate_rejected_before_load(acquisition, batch):
    data = artifact(acquisition, batch.segment.segment_id).model_dump()
    data["dsp"]["gate_stop_ns"] = 200
    with pytest.raises(ValueError):
        CalibrationArtifact.model_validate(data)


def test_no_extrapolation_and_time_bounds(tmp_path, acquisition, batch, config):
    item = artifact(
        acquisition,
        batch.segment.segment_id,
        fit_input_range=(0, 1000),
        valid_time_scopes=(
            CalibrationTimeScope(
                segment_id=batch.segment.segment_id,
                start_ns=0,
                stop_ns=800000,
                reason="synthetic bounded calibration",
            ),
        ),
    )
    ref = write_ref(tmp_path, item)
    output = FeatureBuilder(
        acquisition,
        calibrations=CalibrationStore(
            gain_context_ids={batch.segment.segment_id: "synthetic-HV-v1"}
        ),
    ).build_batch(batch, selected(config, (ref,)))
    assert np.all(output.columns["energy_status"][1:] == 1)
    assert np.isfinite(output.columns["energy_value"][1])


def test_ambiguous_calibration_rejected(tmp_path, acquisition, batch, config):
    a = artifact(acquisition, batch.segment.segment_id)
    refs = (
        write_ref(tmp_path, a),
        write_ref(tmp_path, a.validated_replace(calibration_id="second")),
    )
    with pytest.raises(ValueError, match="ambiguous"):
        FeatureBuilder(acquisition).build_batch(batch, selected(config, refs))
