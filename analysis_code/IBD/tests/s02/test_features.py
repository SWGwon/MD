import json

import numpy as np
import pytest
from conftest import FIXTURE, changed

from ibd_analysis.contracts import ColumnBatch, QualityFlag, observed_or
from ibd_analysis.contracts.api import FEATURE_DTYPES, SCALAR_DTYPES, SIGNAL_CODES
from ibd_analysis.features import (
    SCALAR_LIMITS,
    BaselineBounds,
    FeatureBuilder,
    FeatureSettings,
    SignalScope,
    dependency_snapshot,
    record_from_batch,
    require_cache_match,
)
from ibd_analysis.features.dq import DQAccumulator


def test_s00_signal_truth_and_all_rows(builder, batch, config):
    result = builder.build_batch(batch, config)
    assert len(result.columns["entry_index"]) == len(batch.columns["entry_index"])
    for key in SCALAR_DTYPES:
        np.testing.assert_array_equal(result.columns[key], batch.columns[key])
        assert not result.columns[key].flags.writeable
    truth = json.loads((FIXTURE / "tags.json").read_text())[: batch.entry_stop]
    decode = {v: k for k, v in SIGNAL_CODES.items()}
    actual = [
        observed_or(decode[a], decode[b])
        for a, b in zip(result.columns["signal_ch2"], result.columns["signal_ch3"], strict=True)
    ]
    assert actual == [row["state"] for row in truth]
    assert result.columns["energy_status"][4] == 1  # main rail; tag still present
    assert actual[4] == "true"


def test_batch_record_parity(builder, batch, config):
    result = builder.build_batch(batch, config)
    for row in range(batch.entry_stop):
        event = builder.build_record(record_from_batch(batch, row), config)
        for name in ("qsum_adc_sample", "asymmetry", "main_peak_difference_ns"):
            value = result.columns[name][row]
            assert getattr(event, name) == (float(value) if np.isfinite(value) else None)
        assert event.main_quality_mask == result.columns["main_quality_mask"][row]
        assert event.energy.status == (
            "valid" if result.columns["energy_status"][row] == 0 else "invalid"
        )
        assert [SIGNAL_CODES[s.state] for s in event.veto_signals] == [
            result.columns["signal_ch2"][row],
            result.columns["signal_ch3"][row],
        ]
        assert event.to_json()


@pytest.mark.parametrize("chunk", [1, 2, 4, 7])
def test_chunk_parity(builder, batch, config, chunk):
    whole = builder.build_batch(batch, config)
    parts = []
    for start in range(0, batch.entry_stop, chunk):
        stop = min(start + chunk, batch.entry_stop)
        piece = ColumnBatch(
            batch.segment, start, stop, {k: v[start:stop] for k, v in batch.columns.items()}
        )
        parts.append(builder.build_batch(piece, config))
    for key in FEATURE_DTYPES:
        np.testing.assert_array_equal(
            whole.columns[key], np.concatenate([p.columns[key] for p in parts])
        )


@pytest.mark.parametrize("height,expected", [(29.99, 0), (30.0, 1), (15000.0, 1), (np.nan, 3)])
def test_threshold_and_charge_independence(builder, batch, config, height, expected):
    sample = changed(
        batch,
        PulseHeight_CH2={0: height},
        Charge_CH2={0: np.nan},
        ShortCharge_CH2={0: np.nan},
        PulseStart_T0_CH2={0: 1800.0},
    )
    result = builder.build_batch(sample, config)
    assert result.columns["signal_ch2"][0] == expected  # no ±100ns condition


@pytest.mark.parametrize(
    "peak,flag",
    [
        (0.0, QualityFlag.PEAK_AT_EDGE),
        (18.0, QualityFlag.GATE_CLIPPED),
        (2022.0, QualityFlag.GATE_CLIPPED),
        (-2.0, QualityFlag.TIME_INVALID),
        (3.0, QualityFlag.TIME_INVALID),
    ],
)
def test_peak_and_gate_edges(builder, batch, config, peak, flag):
    output = builder.build_batch(changed(batch, PulseStart_T0_CH0={0: peak}), config)
    assert output.columns["main_quality_mask"][0] & int(flag)


def test_gate_endpoint_unclipped(builder, batch, config):
    sample = changed(batch, PulseStart_T0_CH0={0: 20.0, 1: 2020.0})
    result = builder.build_batch(sample, config)
    assert not np.any(result.columns["main_quality_mask"][:2] & int(QualityFlag.GATE_CLIPPED))


def test_nonpositive_and_nonfinite_preserved(builder, batch, config):
    sample = changed(
        batch,
        Charge_CH0={0: -100.0, 1: np.inf},
        ShortCharge_CH0={0: -100.0, 1: np.inf},
        Charge_CH1={0: 50.0},
        ShortCharge_CH1={0: 50.0},
    )
    result = builder.build_batch(sample, config)
    assert result.columns["qsum_adc_sample"][0] == -50.0
    assert np.isnan(result.columns["asymmetry"][0])
    assert np.isinf(result.columns["Charge_CH0"][1])
    assert np.all(result.columns["energy_status"][:2] == 1)


def test_missing_channels_never_producer_zeros(builder, batch, config):
    sample = changed(batch, ChannelMask={0: 7, 1: 11, 2: 12})
    result = builder.build_batch(sample, config)
    assert result.columns["signal_ch3"][0] == 2
    assert result.columns["signal_ch2"][1] == 2
    assert np.isnan(result.columns["qsum_adc_sample"][2])
    record = builder.build_record(record_from_batch(sample, 2), config)
    assert record.channels[0].charge_adc_sample is None


def test_baseline_scope_and_ch3_survives(acquisition, batch, config):
    settings = FeatureSettings(
        baseline_bounds=(
            BaselineBounds(channel=2, low_adc=10, high_adc=20, reason="synthetic noisy baseline"),
        ),
        signal_scopes=(
            SignalScope(
                channel=3,
                segment_id=batch.segment.segment_id,
                start_ns=0,
                stop_ns=2_000_000,
                reason="synthetic verified time range",
            ),
        ),
    )
    result = FeatureBuilder(acquisition, settings=settings).build_batch(batch, config)
    assert result.columns["signal_ch2"][2] == 3
    assert result.columns["signal_ch3"][2] == 1
    assert result.columns["signal_ch3"][4] == 3
    event = FeatureBuilder(acquisition, settings=settings).build_record(
        record_from_batch(batch, 2), config
    )
    assert event.channels[2].qc_mask & int(QualityFlag.BASELINE_OUTLIER)


def test_quality_options_and_no_new_bits(builder, batch, config):
    config = config.validated_replace(
        quality=config.quality.validated_replace(
            main_min_height_adc=(1e6, 1e6), max_abs_asymmetry=0.001
        )
    )
    result = builder.build_batch(batch, config)
    assert np.all(result.columns["energy_status"] == 1)
    assert np.any(result.columns["signal_ch2"] == 1)


def test_alias_mismatch_not_psd(builder, batch, config):
    sample = changed(batch, ShortCharge_CH0={0: 0.0})
    output = builder.build_batch(sample, config)
    assert output.columns["energy_status"][0] == 1
    assert SCALAR_LIMITS["psd"].status == "unavailable"
    with pytest.raises(ValueError):
        config.validated_replace(psd_enabled=True)


def test_dependency_invalidation(builder, batch, config):
    def make(cfg):
        return dependency_snapshot(
            batch, cfg, builder.settings, builder.acquisition, scalar_dependency_hash="a" * 64
        )

    first = make(config)
    changed_threshold = make(
        config.validated_replace(veto=config.veto.validated_replace(ch2_threshold_adc=40))
    )
    assert first["feature"] != changed_threshold["feature"]
    changed_pair = make(config.validated_replace(dt_max_ns=400_000))
    assert first["feature"] == changed_pair["feature"]
    assert first["calibration"] == changed_pair["calibration"]
    assert first["selection_input"] != changed_pair["selection_input"]
    with pytest.raises(ValueError, match="stale"):
        require_cache_match(first, changed_threshold)


def test_dq_chunk_parity(builder, batch, config):
    whole, split = (
        DQAccumulator(builder, config, bin_width_ns=2_000_000),
        DQAccumulator(builder, config, bin_width_ns=2_000_000),
    )
    whole.update(batch)
    for i in range(batch.entry_stop):
        split.update(
            ColumnBatch(
                batch.segment, i, i + 1, {k: v[i : i + 1] for k, v in batch.columns.items()}
            )
        )
    assert whole.snapshot() == split.snapshot()
    assert sum(b["records"] for b in whole.snapshot()["bins"]) == batch.entry_stop


def test_input_invalid_status_and_qc_are_preserved(builder, batch, config):
    original = record_from_batch(batch, 0)
    channels = list(original.channels)
    channels[0] = channels[0].validated_replace(qc_mask=int(QualityFlag.ADC_RAIL_PROXY))
    channels[2] = channels[2].validated_replace(status="invalid", reason="unverified channel")
    result = builder.build_record(original.validated_replace(channels=tuple(channels)), config)
    assert result.main_quality_mask & int(QualityFlag.ADC_RAIL_PROXY)
    assert result.feature_status == "invalid"
    assert result.veto_signals[0].state == "invalid"
    assert result.channels[2].status == "invalid"


def test_legacy_cache_artifact_participates_in_dependencies(builder, batch, config):
    from test_legacy import legacy_config

    from ibd_analysis.features import feature_config_hash

    cfg = config.validated_replace(purpose="legacy_reproduction", veto=legacy_config())
    with pytest.raises(ValueError, match="cache dependency"):
        feature_config_hash(cfg, builder.settings, builder.acquisition)
    first = feature_config_hash(
        cfg, builder.settings, builder.acquisition, legacy_dependency_hash="a" * 64
    )
    second = feature_config_hash(
        cfg, builder.settings, builder.acquisition, legacy_dependency_hash="b" * 64
    )
    assert first != second


def test_metadata_semantics_are_required():
    from pathlib import Path

    from ibd_analysis.features import AcquisitionSettings

    path = Path(__file__).resolve().parents[2] / "docs/inspection/day4_inventory.json"
    row = json.loads(path.read_text())["files"][0]
    good = dict(
        parameters=row["parameters"],
        strings=row["strings"],
        hardware=row["run_metadata"]["hardware"],
    )
    assert AcquisitionSettings.from_metadata(**good).dsp.gate_stop_ns == 40
    for key, value in [("WaveformDspSchema", 2), ("DspChargeWindowPostNs", 400)]:
        bad = good | {"parameters": good["parameters"] | {key: value}}
        with pytest.raises(ValueError):
            AcquisitionSettings.from_metadata(**bad)
    bad = good | {"strings": good["strings"] | {"DspShortChargeSemantics": "tail_charge"}}
    with pytest.raises(ValueError):
        AcquisitionSettings.from_metadata(**bad)


def test_rebuild_record_uses_new_config(builder, batch, config):
    first = builder.build_record(record_from_batch(batch, 1), config)
    changed_config = config.validated_replace(
        veto=config.veto.validated_replace(ch2_threshold_adc=1e6)
    )
    second = builder.build_record(first, changed_config)
    assert first.source == second.source
    assert first.veto_signals[0].state == "signal"
    assert second.veto_signals[0].state == "no_signal"
    assert first.feature_config_hash != second.feature_config_hash
