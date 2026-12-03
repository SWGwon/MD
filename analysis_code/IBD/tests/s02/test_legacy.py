import csv
import json

import numpy as np
import pytest
from conftest import FIXTURE, changed

from ibd_analysis.contracts import VetoConfig
from ibd_analysis.io.legacy import (
    LEGACY_ALGORITHM,
    LEGACY_DEFINITION,
    LegacyInputs,
    LegacyTagCache,
    artifact_for,
    checked_integer,
    iter_candidates,
)


def make_inputs(tmp_path, manifest):
    source = manifest.files[0]
    fp = source.input_fingerprint.validated_replace(path=str(FIXTURE / "part01.source.json"))
    source = source.validated_replace(input_fingerprint=fp)
    rows = [{"file": f"DAY3/background{i}.root", "entries": 1} for i in range(2)]
    rows.append({"file": "DAY4/part01.root", "entries": source.entry_count})
    fingerprints = [
        {
            "file": r["file"],
            "sha256": str(i + 1) * 64,
            "bytes": 1,
            "mtime_ns": 1,
            "root_latest_cycle": "/phys_tree;2",
        }
        for i, r in enumerate(rows)
    ]
    fingerprints[-1].update(sha256=fp.sha256, bytes=fp.size_bytes, mtime_ns=1)
    metadata = tmp_path / "metadata.json"
    history = tmp_path / "history.json"
    metadata.write_text(json.dumps(rows))
    history.write_text(json.dumps(fingerprints))
    return LegacyInputs(
        artifact_for(metadata), artifact_for(history), (source,), historical_data_root=tmp_path
    ), source


def legacy_config(threshold=30):
    return VetoConfig(
        mode="legacy_inband_veto",
        ch2_threshold_adc=threshold,
        ch3_threshold_adc=threshold,
        threshold_basis="stored historical evidence",
        inband_half_width_ns=100,
        inband_reference="mean_main_global_peak",
        legacy_algorithm=LEGACY_ALGORITHM,
    )


def write_cache(tmp_path, inputs, source, batch, *, corrupt=None):
    n = source.entry_count
    tag2 = np.zeros(n, dtype=bool)
    tag3 = np.zeros(n, dtype=bool)
    tag2[0] = True
    tag3[1] = True
    arrays = dict(
        tag30=tag2 | tag3,
        tag123=tag3.copy(),
        ch2_tag30=tag2,
        ch3_tag30=tag3,
        event_id=batch.columns["EventID"].astype(np.uint32),
        ttt=batch.columns["SyncTime_TTT"].copy(),
        source_root=str(tmp_path / "DAY4/part01.root"),
        source_root_size=source.input_fingerprint.size_bytes,
        source_root_mtime_ns=1,
    )
    if corrupt == "ttt":
        arrays["ttt"][3] += np.uint64(2)
    if corrupt == "or":
        arrays["tag30"][2] = True
    if corrupt == "dtype":
        arrays["tag30"] = arrays["tag30"].astype(np.uint8)
    if corrupt == "rows":
        arrays["tag30"] = arrays["tag30"][:-1]
    if corrupt == "metadata":
        arrays["source_root_size"] += 1
    path = tmp_path / "tags.npz"
    np.savez(path, **arrays)
    report = tmp_path / "tags.json"
    report.write_text(
        json.dumps(
            dict(
                file="DAY4/part01.root",
                entries=n,
                definition="different ±100ns algorithm"
                if corrupt == "algorithm"
                else LEGACY_DEFINITION,
                new_tag30=2,
                new_tag123=1,
            )
        )
    )
    return artifact_for(path, rows=n), artifact_for(report)


def test_restore_file_index_not_part(tmp_path, manifest):
    inputs, source = make_inputs(tmp_path, manifest)
    assert inputs.resolve(2.0, 0.0).file_sha256 == source.input_fingerprint.sha256
    with pytest.raises(ValueError, match="outside selected"):
        inputs.resolve(0.0, 0.0)


@pytest.mark.parametrize("value", [True, -1.0, 1.5, np.nan, np.inf, float(2**53), "1"])
def test_bad_float_ids(value):
    with pytest.raises(ValueError):
        checked_integer(value, upper=2**63, label="entry")


@pytest.mark.parametrize("corrupt", ["ttt", "or", "dtype", "rows", "metadata", "algorithm"])
def test_corrupt_legacy_tags_rejected(tmp_path, manifest, batch, corrupt):
    inputs, source = make_inputs(tmp_path, manifest)
    cache, report = write_cache(tmp_path, inputs, source, batch, corrupt=corrupt)
    with pytest.raises(ValueError):
        LegacyTagCache(cache, report, inputs, source, [batch])


def test_legacy123_no_invented_channel_states(tmp_path, manifest, batch, config):
    inputs, source = make_inputs(tmp_path, manifest)
    cache, report = write_cache(tmp_path, inputs, source, batch)
    # Historical profile requires all channels; replace the S00 missing-channel row here.
    sample = changed(batch, ChannelMask={3: 15})
    loaded = LegacyTagCache(cache, report, inputs, source, [sample])
    states = loaded.signals_for(batch.segment.segment_id, batch.columns, legacy_config())
    assert states[2][0] == 1 and states[3][0] == 0
    assert states[2][1] == 0 and states[3][1] == 1
    with pytest.raises(ValueError, match="no per-channel evidence"):
        loaded.signals_for(batch.segment.segment_id, batch.columns, legacy_config(123))
    with pytest.raises(ValueError, match="cannot be reused"):
        loaded.signals_for(batch.segment.segment_id, batch.columns, config.veto)


def test_reconstruct_123_from_csv(tmp_path, manifest, batch):
    inputs, source = make_inputs(tmp_path, manifest)
    # Every ROOT global peak is outside the main band. Two added in-band channels.
    sample = changed(
        batch,
        ChannelMask={i: 15 for i in range(batch.entry_stop)},
        PulseStart_T0_CH0={i: 1000 for i in range(batch.entry_stop)},
        PulseStart_T0_CH1={i: 1000 for i in range(batch.entry_stop)},
        PulseStart_T0_CH2={i: 1500 for i in range(batch.entry_stop)},
        PulseStart_T0_CH3={i: 1500 for i in range(batch.entry_stop)},
    )
    sample = changed(sample, PulseHeight_CH2={0: 200}, PulseHeight_CH3={1: 500})
    cache, report = write_cache(tmp_path, inputs, source, sample)
    path = tmp_path / "channels.csv"
    fields = [
        "entry",
        "channel",
        "main_mean_peak_ns",
        "global_height_adc",
        "window_max_adc",
        "tag123",
    ]
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for entry, ch, height, inband in [(0, 2, 200, 40), (1, 3, 500, 150)]:
            writer.writerow(
                dict(
                    entry=entry,
                    channel=ch,
                    main_mean_peak_ns=1000,
                    global_height_adc=height,
                    window_max_adc=inband,
                    tag123=inband >= 123,
                )
            )
    loaded = LegacyTagCache(cache, report, inputs, source, [sample], channel_csv=artifact_for(path))
    states = loaded.signals_for(batch.segment.segment_id, sample.columns, legacy_config(123))
    assert states[2].sum() == 0 and states[3].sum() == 1


def test_candidate_rows_preserve_legacy_unit_and_ids(tmp_path, manifest):
    inputs, source = make_inputs(tmp_path, manifest)
    path = tmp_path / "candidates.npz"
    np.savez(
        path,
        candidates=np.array([[2, 5, 6, 50000, 0, 25000, 30000, 0.1, 0.2, 40, 50]], dtype=float),
    )
    rows = list(
        iter_candidates(
            artifact_for(path, rows=1),
            inputs,
            selection_definition="synthetic historical [10,200)us, nominal NPE",
        )
    )
    assert rows[0].prompt.entry_index == 5
    assert rows[0].delayed.entry_index == 6
    assert rows[0].prompt.file_sha256 == source.input_fingerprint.sha256
    assert rows[0].legacy_values[-2:] == (40, 50)
    assert rows[0].algorithm == LEGACY_ALGORITHM


@pytest.mark.parametrize("column,value", [(0, 0), (1, 1.5), (2, 1000), (3, -1), (4, 2)])
def test_bad_candidate_rows(tmp_path, manifest, column, value):
    inputs, _ = make_inputs(tmp_path, manifest)
    row = np.array([[2, 5, 6, 50000, 0, 25000, 30000, 0.1, 0.2, 40, 50]], dtype=float)
    row[0, column] = value
    path = tmp_path / "candidates.npz"
    np.savez(path, candidates=row)
    with pytest.raises(ValueError):
        list(iter_candidates(artifact_for(path), inputs, selection_definition="test legacy window"))


def test_nominal_npe_scale_and_columns(tmp_path, manifest):
    inputs, _ = make_inputs(tmp_path, manifest)
    row = np.array([[2, 5, 6, 50000, 0, 25000, 30000, 0.1, 0.2, 50, 60]], dtype=float)
    path = tmp_path / "nominal.npz"
    np.savez(path, candidates=row, npe_per_adc_sample=0.002)
    result = list(iter_candidates(artifact_for(path), inputs, selection_definition="legacy only"))
    assert result[0].nominal_npe_per_adc_sample == 0.002
    np.savez(path, candidates=row, npe_per_adc_sample=0.003)
    with pytest.raises(ValueError, match="nominal NPE"):
        list(iter_candidates(artifact_for(path), inputs, selection_definition="legacy only"))
    np.savez(path, candidates=row, columns=["wrong_column"])
    with pytest.raises(ValueError, match="column order"):
        list(iter_candidates(artifact_for(path), inputs, selection_definition="legacy only"))
