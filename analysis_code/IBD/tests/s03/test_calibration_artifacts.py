import hashlib
import json

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.contracts import CalibrationRef, CandidatePair, CutFlag
from ibd_analysis.features import CalibrationArtifact, CalibrationStore
from ibd_analysis.selection import SelectionStage
from ibd_analysis.selection.artifacts import SelectionWriter

from .support import batch, builder, config, prepare, slices


def test_public_s02_calibration_and_main_failures_are_separate(tmp_path):
    raw = batch(
        [0, 800, 840, 1200, 1240, 1600],
        changes={
            "PulseHeight_CH0": {1: 10, 4: 10},
            "Charge_CH0": {3: 10000, 4: 10000},
            "ShortCharge_CH0": {3: 10000, 4: 10000},
        },
    )
    plain = builder()
    artifact = CalibrationArtifact(
        calibration_id="s03-synthetic-direct",
        input_unit="ADC_sample",
        output_unit="calibrated_MeV",
        status="validated",
        acquisition=plain.acquisition,
        valid_segment_ids=(raw.segment.segment_id,),
        gain_context_id="synthetic-gain",
        hv_volts=(1400, 1400),
        gain=(1e7, 1e7),
        gain_evidence="synthetic",
        termination_ohm=50,
        adc_divider="2^bits",
        coefficients=(0.001, 0.001),
        coefficient_uncertainties=(0.0001, 0.0001),
        offset_uncertainty=0.1,
        fit_input_range=(0, 14000),
        valid_output_range=(0, 100),
        fit_evidence="synthetic",
        uncertainty_method="synthetic",
        validation_evidence="synthetic",
    )
    path = tmp_path / "calibration.json"
    path.write_text(artifact.to_json())
    ref = CalibrationRef(
        artifact_path=str(path),
        artifact_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        evidence="synthetic",
        **{
            k: getattr(artifact, k)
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
    cfg = config(final_selection="all_pairs")
    cfg = cfg.validated_replace(
        prompt=cfg.prompt.validated_replace(unit="calibrated_MeV", low=1, high=100),
        delayed=cfg.delayed.validated_replace(unit="calibrated_MeV", low=1, high=100),
        calibrations=(ref,),
        quality=cfg.quality.validated_replace(main_min_height_adc=(123, 123)),
        multiplicity=cfg.multiplicity.validated_replace(
            main_like_window=cfg.prompt.validated_replace(unit="calibrated_MeV", low=1, high=100),
            shared_event_policy="allow",
            max_extra_events=99,
        ),
    )
    b = builder(
        calibrations=CalibrationStore(gain_context_ids={raw.segment.segment_id: "synthetic-gain"})
    )
    prepared = prepare(raw, cfg, b)
    assert prepared.main_pass.tolist() == [True, False, True, True, False, True]
    assert prepared.calibration_pass.tolist() == [True, True, True, False, False, True]
    stage = SelectionStage(raw.segment, cfg, prepared.provenance)
    stage.feed(prepared)
    pairs = [r for block in stage.drain() for r in block.iter_candidates()]
    a = next(r for r in pairs if r.prompt.entry_index == 1)
    b = next(r for r in pairs if r.prompt.entry_index == 3)
    assert a.failed_mask & CutFlag.MAIN_QUALITY and not a.failed_mask & CutFlag.CALIBRATION
    assert b.failed_mask & CutFlag.MAIN_QUALITY and b.failed_mask & CutFlag.CALIBRATION
    assert stage.record_counts["main_pass"] == 4 and stage.record_counts["calibration_pass"] == 4


def test_streamed_typed_artifacts_roundtrip_and_complete_gate(tmp_path):
    raw = batch([0, 800, 840, 1200, 1240, 1600])
    cfg = config()
    writer = SelectionWriter(tmp_path / "result", buffer_rows=1)
    stage = None
    expected = []
    for chunk in slices(raw, 2):
        prepared = prepare(chunk, cfg)
        if stage is None:
            stage = SelectionStage(raw.segment, cfg, prepared.provenance)
        writer.write_input(prepared)
        stage.feed(prepared)
        for block in stage.drain():
            expected.extend(block.iter_candidates())
            writer.write_block(block)
    writer.close(stages=[stage])
    stored = [
        CandidatePair.model_validate(r)
        for r in pq.read_table(tmp_path / "result/pairs.parquet").to_pylist()
    ]
    assert stored == expected
    records = pq.read_table(tmp_path / "result/records.parquet")
    assert records.column("SyncTime_TTT").type.bit_width == 64
    assert records.column("SyncTime_TTT").to_pylist() == raw.columns["SyncTime_TTT"].tolist()
    assert json.loads((tmp_path / "result/selection.json").read_text())["complete"] is True
    assert json.loads((tmp_path / "result/inputs.json").read_text())[0] == stage.provenance


def test_checkpoint_detects_array_corruption(tmp_path):
    import pytest

    raw = batch([0, 800, 840, 1600])
    cfg = config()
    prepared = prepare(next(slices(raw, 2)), cfg)
    stage = SelectionStage(raw.segment, cfg, prepared.provenance)
    stage.feed(prepared)
    list(stage.drain())
    path = tmp_path / "state.npz"
    stage.checkpoint(path)
    with np.load(path, allow_pickle=False) as f:
        arrays = {k: f[k].copy() for k in f.files}
    arrays["tag"][0] = 1
    np.savez(path, **arrays)
    with pytest.raises(ValueError, match="integrity"):
        SelectionStage.restore(path, expected_provenance=prepared.provenance)


def test_artifact_complete_marker_requires_every_input_and_output_row(tmp_path):
    import pytest

    raw = batch([0, 800, 840, 1600])
    cfg = config()
    prepared = prepare(raw, cfg)
    stage = SelectionStage(raw.segment, cfg, prepared.provenance)
    stage.feed(prepared)
    list(stage.drain())
    writer = SelectionWriter(tmp_path / "incomplete")
    writer.write_input(prepared)
    with pytest.raises(ValueError, match="written rows"):
        writer.close(stages=[stage])
    assert not (tmp_path / "incomplete/selection.json").exists()


def test_checkpoint_gain_context_and_cursor_corruption_are_rejected(tmp_path):
    import copy

    import pytest

    raw = batch([0, 800, 840, 1600])
    cfg = config()
    prepared = prepare(next(slices(raw, 2)), cfg)
    stage = SelectionStage(raw.segment, cfg, prepared.provenance)
    stage.feed(prepared)
    list(stage.drain())
    path = tmp_path / "state.npz"
    stage.checkpoint(path)
    changed = copy.deepcopy(prepared.provenance)
    changed["gain_context_ids"][raw.segment.segment_id] = "changed-HV-context"
    with pytest.raises(ValueError, match="stale checkpoint"):
        SelectionStage.restore(path, expected_provenance=changed)
    with np.load(path, allow_pickle=False) as f:
        arrays = {k: f[k].copy() for k in f.files}
    meta = json.loads(str(arrays["_meta"].item()))
    meta["core_entry"] = 3
    arrays["_meta"] = np.array(json.dumps(meta))
    np.savez(path, **arrays)
    with pytest.raises(ValueError, match="metadata integrity"):
        SelectionStage.restore(path, expected_provenance=prepared.provenance)
