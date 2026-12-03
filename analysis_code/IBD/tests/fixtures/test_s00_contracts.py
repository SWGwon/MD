import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import uproot
from generate_s00 import generate

from ibd_analysis.contracts import (
    FEATURE_DTYPES,
    SCALAR_DTYPES,
    AnalysisConfig,
    AnalysisResult,
    BackgroundSummary,
    CalibrationRef,
    ColumnBatch,
    DatasetManifest,
    EventFeatures,
    ExposureSummary,
    FileFingerprint,
    MeasuredEnergy,
    QualityFlag,
    SourceEventRef,
    VetoTag,
    WaveformLookup,
    candidate_pair_id,
    content_hash,
    observed_or,
    source_event_id,
    validate_config_for_manifest,
    validate_event_context,
    validate_tag_config,
)

FIXTURE = Path(__file__).parent / "s00"


def read(name):
    return json.loads((FIXTURE / name).read_text())


@pytest.fixture
def config():
    return AnalysisConfig.read_json(FIXTURE / "config.json")


@pytest.fixture
def manifest():
    return DatasetManifest.read_json(FIXTURE / "manifest.json")


@pytest.mark.parametrize(
    "name,model",
    [
        ("config.json", AnalysisConfig),
        ("manifest.json", DatasetManifest),
        ("result.json", AnalysisResult),
        ("events.json", EventFeatures),
        ("tags.json", VetoTag),
        ("waveform_lookups.json", WaveformLookup),
    ],
)
def test_json_round_trip(name, model):
    payload = read(name)
    for row in payload if isinstance(payload, list) else [payload]:
        obj = model.model_validate(row)
        assert model.from_json(obj.to_json()) == obj
        assert json.loads(obj.to_json()) == row


def test_nested_contract_round_trip(manifest):
    result = AnalysisResult.read_json(FIXTURE / "result.json")
    for obj in (*manifest.segments, *result.candidates, result.exposure):
        assert type(obj).from_json(obj.to_json()) == obj
    result.validate_manifest(manifest)
    manifest.require_analysis_ready()


def test_fixture_deterministic_and_ids_match_source_bytes(tmp_path):
    summary = generate(tmp_path)
    assert summary["event_count"] == 16
    assert summary["example_pair_count"] == 3
    assert {p.name for p in FIXTURE.glob("*.json")} == {p.name for p in tmp_path.glob("*.json")}
    for p in FIXTURE.glob("*.json"):
        assert p.read_bytes() == (tmp_path / p.name).read_bytes()
    for f in read("manifest.json")["files"]:
        fp = f["input_fingerprint"]
        assert hashlib.sha256((FIXTURE / fp["path"]).read_bytes()).hexdigest() == fp["sha256"]
    events = read("events.json")
    assert len({e["source"]["source_id"] for e in events}) == 16
    first, restarted = events[0], events[11]
    assert first["event_id"] == restarted["event_id"] == 0
    assert first["ttt"] == restarted["ttt"]
    assert first["source"]["source_id"] != restarted["source"]["source_id"]
    assert first["segment_id"] != restarted["segment_id"]


def test_id_definition_is_independent_of_path_and_config(config):
    sha = "ab" * 32
    index = 2**53 + 1
    ref = SourceEventRef.create(sha, 2, index)
    expected_bytes = json.dumps(
        ["source-event", 1, sha, "phys_tree", 2, index], separators=(",", ":")
    ).encode()
    assert ref.source_id == "event:v1:" + hashlib.sha256(expected_bytes).hexdigest()
    assert SourceEventRef.from_json(ref.to_json()).entry_index == index
    assert isinstance(json.loads(ref.to_json())["entry_index"], int)
    assert ref.source_id != source_event_id(sha, "phys_tree", 1, index)
    assert ref.source_id != source_event_id("cd" * 32, "phys_tree", 2, index)
    second = SourceEventRef.create(sha, 2, index + 1)
    pair = candidate_pair_id(ref.source_id, second.source_id)
    assert pair != candidate_pair_id(second.source_id, ref.source_id)
    assert config.validated_replace(dt_max_ns=500000).fingerprint() != config.fingerprint()
    assert pair == candidate_pair_id(ref.source_id, second.source_id)
    with pytest.raises(ValueError):
        candidate_pair_id(ref.source_id, ref.source_id)


@pytest.mark.parametrize("entry", [-1, 1.0, True, "1", 2**63])
def test_invalid_integer_identity(entry):
    with pytest.raises(ValueError):
        SourceEventRef.create("ab" * 32, 2, entry)


# Explicit truth table; neither a boolean cast nor a duplicated implementation.
@pytest.mark.parametrize(
    "ch2,ch3,expected",
    [
        ("signal", "signal", "true"),
        ("signal", "no_signal", "true"),
        ("signal", "unobserved", "true"),
        ("signal", "invalid", "true"),
        ("no_signal", "signal", "true"),
        ("no_signal", "no_signal", "false"),
        ("no_signal", "unobserved", "unknown"),
        ("no_signal", "invalid", "unknown"),
        ("unobserved", "signal", "true"),
        ("unobserved", "no_signal", "unknown"),
        ("unobserved", "unobserved", "unknown"),
        ("unobserved", "invalid", "unknown"),
        ("invalid", "signal", "true"),
        ("invalid", "no_signal", "unknown"),
        ("invalid", "unobserved", "unknown"),
        ("invalid", "invalid", "unknown"),
    ],
)
def test_or_truth_table(ch2, ch3, expected):
    assert observed_or(ch2, ch3) == expected


def test_saturation_and_unknown_do_not_become_clean(config):
    events = {
        e["source"]["source_id"]: EventFeatures.model_validate(e) for e in read("events.json")
    }
    tags = {t["source"]["source_id"]: VetoTag.model_validate(t) for t in read("tags.json")}
    expected = read("expected.json")
    rail_id = expected["labels"]["part01:main_and_veto_rail"]
    assert events[rail_id].main_quality_mask & QualityFlag.ADC_RAIL_PROXY
    assert events[rail_id].feature_status == "invalid"
    assert tags[rail_id].state == "true"
    assert events[rail_id].channels[2].status == "valid"
    unknown_id = expected["labels"]["part01:unknown"]
    assert events[unknown_id].channels[2].charge_adc_sample is None
    assert tags[unknown_id].state == "unknown"
    for tag in tags.values():
        validate_tag_config(tag, config)
    assert {
        state: sum(t.state == state for t in tags.values())
        for state in ("true", "false", "unknown")
    } == expected["tag_counts"]
    with pytest.raises(ValueError):
        tags[unknown_id].validated_replace(state="false")
    with pytest.raises(ValueError):
        validate_tag_config(
            tags[rail_id],
            config.validated_replace(veto=config.veto.validated_replace(ch2_threshold_adc=31)),
        )


@pytest.mark.parametrize(
    "path,value",
    [
        (("ttt_tick_ns",), 16),
        (("ttt_tick_ns",), 8.0),
        (("dt_min_ns",), -1),
        (("dt_max_ns",), 5000),
        (("dt_min_ns",), 5.5),
        (("dt_max_ns",), True),
        (("dt_max_ns",), "200000"),
        (("schema_version",), "2.0.0"),
        (("veto", "logic"), "AND"),
        (("veto", "ch2_threshold_adc"), 0),
        (("veto", "ch3_threshold_adc"), "30"),
        (("veto", "ch3_threshold_adc"), float("nan")),
        (("veto", "threshold_unit"), "mV"),
        (("veto", "inband_half_width_ns"), 100),
        (("veto", "unknown_policy"), "clean"),
        (("veto", "reject_same_record"), False),
        (("veto", "history_population"), "main_selected_records"),
        (("main_channels",), [1, 0]),
        (("veto_channels",), [3, 2]),
        (("prompt", "unit"), "MeV"),
        (("prompt", "high"), 1000),
        (("psd_enabled",), True),
        (("psd_enabled",), 0),
        (("dsp", "sample_period_ns"), 4),
        (("dsp", "gate_stop_ns"), 200),
        (("multiplicity", "main_like_window"), None),
        (("multiplicity", "shared_event_policy"), "allow"),
        (("quality", "reject_main_rail_proxy"), "true"),
        (("typo_key",), 1),
    ],
)
def test_invalid_config_is_rejected(path, value):
    data = read("config.json")
    parent = data
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    with pytest.raises(ValueError):
        AnalysisConfig.model_validate(data)


@pytest.mark.parametrize(
    "payload",
    [
        '{"schema_version":"1.0.0","schema_version":"1.0.0"}',
        '{"value": NaN}',
        '{"value": Infinity}',
    ],
)
def test_strict_json_rejects_ambiguous_input(payload):
    with pytest.raises(ValueError):
        AnalysisConfig.from_json(payload)


def test_config_hash_uses_normalized_defaults_and_key_order(config):
    payload = config.model_dump(mode="json")
    payload.pop("pair_generation")
    assert AnalysisConfig.from_json(json.dumps(payload, sort_keys=False)).fingerprint() == (
        config.fingerprint()
    )
    assert content_hash({"b": 2, "a": 1}) == content_hash({"a": 1, "b": 2})


def test_root_raw_legacy_capabilities_and_direct_mev(config, manifest):
    validate_config_for_manifest(config, manifest)
    assert manifest.capabilities.psd.status == "unavailable"
    assert manifest.capabilities.daq_live_time.status == "unknown"
    raw = config.validated_replace(veto=config.veto.validated_replace(mode="recorded_pulse_or"))
    with pytest.raises(ValueError, match="waveforms"):
        validate_config_for_manifest(raw, manifest)
    legacy = config.validated_replace(
        purpose="legacy_reproduction",
        profile_name="legacy_inband_veto",
        veto=config.veto.validated_replace(
            mode="legacy_inband_veto",
            inband_half_width_ns=100,
            inband_reference="mean_main_global_peak",
            legacy_algorithm="legacy_coincident_veto_20260909",
        ),
    )
    assert AnalysisConfig.from_json(legacy.to_json()) == legacy
    for threshold in (31, 100):
        with pytest.raises(ValueError, match="legacy"):
            legacy.veto.validated_replace(ch2_threshold_adc=threshold, ch3_threshold_adc=threshold)
    with pytest.raises(ValueError, match="legacy"):
        validate_config_for_manifest(legacy, manifest)
    reference = CalibrationRef(
        calibration_id="synthetic-direct-adc-mev",
        artifact_path="not-real-calibration.json",
        artifact_sha256="ab" * 32,
        output_unit="calibrated_MeV",
        status="validated",
        valid_segment_ids=tuple(s.segment_id for s in manifest.segments),
        evidence="synthetic schema test only",
    )
    mev = config.validated_replace(
        prompt=config.prompt.validated_replace(unit="calibrated_MeV"),
        delayed=config.delayed.validated_replace(unit="calibrated_MeV"),
        multiplicity=config.multiplicity.validated_replace(
            main_like_window=config.multiplicity.main_like_window.validated_replace(
                unit="calibrated_MeV"
            )
        ),
        calibrations=(reference,),
    )
    with pytest.raises(ValueError, match="calibration"):
        validate_config_for_manifest(mev, manifest)
    available = manifest.validated_replace(
        capabilities=manifest.capabilities.validated_replace(
            mev_calibration=manifest.capabilities.mev_calibration.validated_replace(
                status="available", reason="synthetic test calibration"
            )
        )
    )
    validate_config_for_manifest(mev, available)  # No mandatory intermediate NPE.
    with pytest.raises(ValueError, match="cover"):
        validate_config_for_manifest(
            mev.validated_replace(
                calibrations=(
                    reference.validated_replace(
                        valid_segment_ids=(manifest.segments[0].segment_id,)
                    ),
                )
            ),
            available,
        )
    with pytest.raises(ValueError, match="chain"):
        mev.validated_replace(calibrations=())


def test_manifest_duplicates_cycles_and_preview_are_distinct(manifest):
    with pytest.raises(ValueError, match="duplicate"):
        manifest.validated_replace(files=(manifest.files[0], manifest.files[0]))
    with pytest.raises(ValueError, match="latest"):
        manifest.files[0].validated_replace(tree_cycle=1)
    with pytest.raises(ValueError, match="fingerprint"):
        FileFingerprint(
            path="preview.root", size_bytes=1, verification="metadata_only", sha256="ab" * 32
        )
    f = manifest.files[0]
    preview_file = f.validated_replace(
        file_id=None,
        input_fingerprint=(
            f.input_fingerprint.validated_replace(verification="metadata_only", sha256=None)
        ),
    )
    preview = manifest.validated_replace(files=(preview_file,), segments=())
    with pytest.raises(ValueError, match="full hashes"):
        preview.require_analysis_ready()
    with pytest.raises(ValueError, match="cover"):
        manifest.validated_replace(segments=()).require_analysis_ready()
    moved = f.validated_replace(
        input_fingerprint=f.input_fingerprint.validated_replace(path="elsewhere/source.json")
    )
    assert moved.file_id == f.file_id
    assert moved.fingerprint() != f.fingerprint()
    snapshot = "exact embedded config\n"
    verified = f.validated_replace(
        config_snapshot=snapshot,
        config_hash_verification="verified",
        embedded_config_sha256=hashlib.sha256(snapshot.encode()).hexdigest(),
    )
    assert verified.input_fingerprint.sha256 != verified.embedded_config_sha256
    with pytest.raises(ValueError, match="contradicts"):
        verified.validated_replace(config_snapshot=snapshot + " ")


def test_uint64_timing_and_context(manifest):
    segment = manifest.segments[0]
    event = EventFeatures.model_validate(read("events.json")[1])
    huge = 2**63 + 2**53
    high_seg = segment.validated_replace(first_ttt=huge, last_ttt=huge + 1000000)
    high_event = event.validated_replace(ttt=huge + 100000)
    validate_event_context(high_event, high_seg)
    assert EventFeatures.from_json(high_event.to_json()).ttt == huge + 100000
    with pytest.raises(ValueError, match="integer"):
        segment.validated_replace(elapsed_ns=16000000)
    with pytest.raises(ValueError, match="integer"):
        validate_event_context(high_event.validated_replace(local_ns=800008), high_seg)
    with pytest.raises(ValueError):
        high_event.validated_replace(ttt=2**64)


def test_exposure_unknown_and_background_negative():
    exposure = AnalysisResult.read_json(FIXTURE / "result.json").exposure
    assert ExposureSummary.from_json(exposure.to_json()).daq_live_time_s is None
    for changes in (
        {"daq_live_time_s": 0.016},
        {"good_time_s": 1.0},
        {"observed_veto_excluded_s": 0.1},
        {"analysis_exposure_s": 0.017},
    ):
        with pytest.raises(ValueError):
            exposure.validated_replace(**changes)
    bg = BackgroundSummary(
        control="off_time",
        status="unvalidated",
        on_count=5,
        off_count=20,
        alpha=0.5,
        alpha_definition="synthetic only",
        excess=-5,
        uncertainty_method="unvalidated; no covariance estimate",
    )
    assert BackgroundSummary.from_json(bg.to_json()).excess == -5
    with pytest.raises(ValueError):
        bg.validated_replace(excess=0)
    with pytest.raises(ValueError):
        bg.validated_replace(status="validated")


def test_pair_and_result_reject_stale_and_cross_segment_data(manifest):
    result = AnalysisResult.read_json(FIXTURE / "result.json")
    ambiguous, _, accepted = result.candidates
    assert ambiguous.shares_event and ambiguous.multiplicity_extra_count == 1
    assert ambiguous.prompt.source_id == result.candidates[1].prompt.source_id
    assert accepted.selection_state == "accepted"
    for changes in ({"dt_ns": 1}, {"selection_state": "accepted"}, {"failed_mask": 1 << 20}):
        with pytest.raises(ValueError):
            ambiguous.validated_replace(**changes)
    with pytest.raises(ValueError, match="boundaries"):
        ambiguous.validated_replace(
            delayed=accepted.delayed,
            pair_id=candidate_pair_id(ambiguous.prompt.source_id, accepted.delayed.source_id),
        )
    with pytest.raises(ValueError, match="stale"):
        result.validated_replace(
            candidates=(ambiguous.validated_replace(config_hash="cd" * 32), *result.candidates[1:])
        )
    with pytest.raises(ValueError, match="complete"):
        result.validated_replace(status="complete", completed_stages=())
    with pytest.raises(ValueError, match="manifest"):
        result.validate_manifest(manifest.validated_replace(warnings=("changed",)))
    with pytest.raises(ValueError):
        accepted.validated_replace(evaluated_mask=1)
    with pytest.raises(ValueError):
        MeasuredEnergy(value=8, unit="calibrated_MeV", status="valid")


def test_column_batch_and_parquet_preserve_types(manifest, tmp_path):
    segment = manifest.segments[0]
    columns = {name: np.zeros(2, dtype=dtype) for name, dtype in SCALAR_DTYPES.items()}
    columns["entry_index"][:] = [0, 1]
    columns["SyncTime_TTT"][:] = [2**63 + 1, 2**63 + 3]
    columns["Charge_CH0"][0] = np.nan
    batch = ColumnBatch(segment, 0, 2, columns)
    columns["entry_index"][0] = 99
    assert batch.columns["entry_index"][0] == 0
    assert np.isnan(batch.columns["Charge_CH0"][0])
    with pytest.raises(ValueError):
        batch.columns["entry_index"][0] = 99
    bad = dict(batch.columns)
    bad["SyncTime_TTT"] = bad["SyncTime_TTT"].astype("float64")
    with pytest.raises(ValueError, match="dtype"):
        ColumnBatch(segment, 0, 2, bad)
    table = pa.table(
        {
            "ttt": pa.array(batch.columns["SyncTime_TTT"]),
            "entry_index": pa.array([2**53 + 1, 2**53 + 2], type=pa.int64()),
        }
    )
    pq.write_table(table, tmp_path / "small.parquet")
    assert pq.read_table(tmp_path / "small.parquet").equals(table)


def test_feature_energy_contract(manifest):
    event = EventFeatures.model_validate(read("events.json")[0])
    energy = MeasuredEnergy(
        value=8, unit="calibrated_MeV", status="valid", calibration_id="synthetic-direct-mev"
    )
    calibrated = event.validated_replace(energy=energy, calibration_id=energy.calibration_id)
    assert EventFeatures.from_json(calibrated.to_json()).energy == energy
    with pytest.raises(ValueError, match="calibration_id"):
        event.validated_replace(energy=energy)
    arrays = {
        name: np.zeros(1, dtype=dtype) for name, dtype in (SCALAR_DTYPES | FEATURE_DTYPES).items()
    }
    arrays["energy_calibration_index"][:] = -1
    batch = ColumnBatch(manifest.segments[0], 0, 1, arrays)
    assert batch.columns["energy_value"].dtype == np.dtype("float64")
    arrays["energy_value"][:] = np.nan
    with pytest.raises(ValueError, match="finite"):
        ColumnBatch(manifest.segments[0], 0, 1, arrays)
    arrays["energy_status"][:] = 2
    assert np.isnan(ColumnBatch(manifest.segments[0], 0, 1, arrays).columns["energy_value"][0])
    del arrays["energy_status"]
    with pytest.raises(ValueError, match="every"):
        ColumnBatch(manifest.segments[0], 0, 1, arrays)


def test_uproot_installation_reads_synthetic_latest_cycle(tmp_path):
    path = tmp_path / "smoke.root"
    with uproot.recreate(path) as root:
        for values in ([1], [2, 3]):
            tree = root.mktree("phys_tree", {"SyncTime_TTT": "uint64"})
            tree.extend({"SyncTime_TTT": np.array(values, dtype="uint64")})
    with uproot.open(path) as root:
        assert root["phys_tree"].num_entries == 2
        assert root["phys_tree;1"].num_entries == 1
        assert root["phys_tree"].arrays(library="np")["SyncTime_TTT"].dtype == np.dtype("uint64")


@pytest.mark.parametrize(
    "command",
    [
        [
            "validate-config",
            str(FIXTURE / "config.json"),
            "--manifest",
            str(FIXTURE / "manifest.json"),
        ],
        ["validate-manifest", str(FIXTURE / "manifest.json"), "--analysis-ready"],
        ["schema", "AnalysisResult"],
    ],
)
def test_cli_machine_readable(command):
    proc = subprocess.run(
        [sys.executable, "-m", "ibd_analysis.cli", *command], capture_output=True, text=True
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)
    assert not proc.stderr


def test_cli_error_and_backend_does_not_import_qt(tmp_path):
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema_version": "bad"}')
    proc = subprocess.run(
        [sys.executable, "-m", "ibd_analysis.cli", "validate-config", str(invalid)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2 and not proc.stdout
    assert "error" in json.loads(proc.stderr)
    clean = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import ibd_analysis.contracts; "
            "assert not any(m.startswith('PySide6') for m in sys.modules)",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    assert clean.returncode == 0, clean.stderr
