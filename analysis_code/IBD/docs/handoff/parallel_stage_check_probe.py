"""Read-only interface audit; writes only its evidence and temporary synthetic files.

Run from the IBD root with .venv/bin/python. This is not an S03 selector.
"""

import hashlib
import json
import runpy
import tempfile
import time
from pathlib import Path

import numpy as np

from ibd_analysis.contracts import (
    ENERGY_STATUS_CODES,
    FEATURE_DTYPES,
    SCALAR_DTYPES,
    SIGNAL_CODES,
    AnalysisConfig,
    CalibrationRef,
    ColumnBatch,
    DatasetManifest,
    EventFeatures,
    SourceEventRef,
    SourceRecord,
    VetoTag,
    content_hash,
    observed_or,
    validate_event_context,
    validate_tag_config,
)
from ibd_analysis.features import (
    AcquisitionSettings,
    CalibrationArtifact,
    CalibrationStore,
    FeatureBuilder,
    FeatureSettings,
)
from ibd_analysis.features.core import record_columns, record_from_batch
from ibd_analysis.features.settings import SignalScope
from ibd_analysis.gui.fixture import load_fixture
from ibd_analysis.gui.viewmodels import EventDetail
from ibd_analysis.io.cache import ScalarCache, scalar_dependencies
from ibd_analysis.io.manifest import build_manifest
from ibd_analysis.io.raw import WaveformProvider
from ibd_analysis.io.root import RootReader


def acquisition(source):
    metadata = source.metadata
    return AcquisitionSettings.from_metadata(
        parameters=metadata["parameters"],
        strings=metadata["strings"],
        hardware=metadata["run_metadata"]["hardware"],
    )


def prefix(reader, manifest, segment, chunk, builder, config, count=8192):
    columns = {name: [] for name in SCALAR_DTYPES | FEATURE_DTYPES}
    iterator = reader.iter_batches(manifest, segment_ids=[segment.segment_id], chunk_entries=chunk)
    batches = 0
    try:
        for batch in iterator:
            batches += 1
            # Feed each actual S01 output directly to S02, including the nonzero-start chunk.
            source_batch = batch
            batch = builder.build_batch(source_batch, config)
            for name in SCALAR_DTYPES:
                np.testing.assert_array_equal(batch.columns[name], source_batch.columns[name])
            take = min(batch.entry_stop, count) - batch.entry_start
            for name in columns:
                columns[name].append(batch.columns[name][:take])
            if batch.entry_stop >= count:
                break
    finally:
        iterator.close()
    return ColumnBatch(
        segment, 0, count, {name: np.concatenate(values) for name, values in columns.items()}
    ), batches


def real_interfaces(manifest, config):
    result = []
    root_reader = RootReader()
    cache = ScalarCache("cache/S01/day4_scalar")
    cache_reader = RootReader(cache=cache)
    for part in (1, 29, 58):
        started = time.perf_counter()
        source = next(f for f in manifest.files if f.part == part)
        segment = next(s for s in manifest.segments if s.file_id == source.file_id)
        assert cache.has(source, segment), "audit must not create missing cache"
        acq = acquisition(source)
        builder = FeatureBuilder(acq)
        batch, root_chunks = prefix(root_reader, manifest, segment, 4096, builder, config)
        reopened, cache_chunks = prefix(cache_reader, manifest, segment, 5003, builder, config)
        for name in SCALAR_DTYPES:
            np.testing.assert_array_equal(batch.columns[name], reopened.columns[name])
        out = batch
        again = reopened
        assert set(out.columns) == set(SCALAR_DTYPES) | set(FEATURE_DTYPES)
        for name in out.columns:
            np.testing.assert_array_equal(out.columns[name], again.columns[name])
            assert not out.columns[name].flags.writeable
        sample_rows = sorted(set([0, 1, 4095, 4096, 8191] + list(range(500, 8192, 1000))))
        row_results = []
        for row in sample_rows:
            ref = SourceEventRef.create(source.input_fingerprint.sha256, source.tree_cycle, row)
            root_reader.register_sources([ref])
            record = root_reader.read_record(manifest, ref.source_id)
            converted = record_from_batch(batch, row, run_number=source.run_number)
            # Ingestion and S02 adapter may use different human-readable reason strings.
            for key in (
                "source",
                "segment_id",
                "event_id",
                "board_event_counter",
                "ttt",
                "local_ns",
                "channel_mask",
                "record_length_samples",
            ):
                assert getattr(record, key) == getattr(converted, key)
            event = builder.build_record(record, config)
            validate_event_context(event, segment)
            assert EventFeatures.from_json(event.to_json()) == event
            for name in ("qsum_adc_sample", "asymmetry", "main_peak_difference_ns"):
                value = out.columns[name][row]
                assert getattr(event, name) == (float(value) if np.isfinite(value) else None)
            assert event.main_quality_mask == int(out.columns["main_quality_mask"][row])
            assert ENERGY_STATUS_CODES[event.energy.status] == out.columns["energy_status"][row]
            for channel, state in zip((2, 3), event.veto_signals, strict=True):
                assert SIGNAL_CODES[state.state] == out.columns[f"signal_ch{channel}"][row]
            row_results.append(ref.source_id)
        provider = WaveformProvider(
            lambda sid: root_reader.read_record(manifest, sid), manifest.files, acq
        )
        lookup = provider.locate(event.source.source_id)
        assert lookup.status == "missing"
        tag = VetoTag(
            source=event.source,
            segment_id=event.segment_id,
            local_ns=event.local_ns,
            ch2=event.veto_signals[0],
            ch3=event.veto_signals[1],
            state=observed_or(*(s.state for s in event.veto_signals)),
            mode=config.veto.mode,
            algorithm_version="interface-probe-only-no-history",
            veto_config_hash=config.veto.fingerprint(),
        )
        validate_tag_config(tag, config)
        EventDetail(event, tag, lookup)
        last_ref = SourceEventRef.create(
            source.input_fingerprint.sha256, source.tree_cycle, source.entry_count - 1
        )
        last = builder.build_record(root_reader.read_source(manifest, last_ref), config)
        validate_event_context(last, segment)
        assert last.local_ns == segment.elapsed_ns
        dependencies = builder.dependency_snapshot(
            batch, config, scalar_dependency_hash=content_hash(scalar_dependencies(source, segment))
        )
        result.append(
            {
                "part": part,
                "source_sha256": source.input_fingerprint.sha256,
                "segment_id": segment.segment_id,
                "prefix_records": 8192,
                "root_chunks": root_chunks,
                "root_chunk_size": 4096,
                "cache_chunks": cache_chunks,
                "cache_chunk_size": 5003,
                "row_samples": len(sample_rows),
                "row_source_ids": row_results,
                "last_record_preserved": True,
                "s02_to_s05_missing_detail": "passed",
                "dependencies": dependencies,
                "seconds": time.perf_counter() - started,
            }
        )
    return result


def semantic_probes(manifest, config, temporary):
    fixture = DatasetManifest.read_json("tests/fixtures/s00/manifest.json")
    original = json.loads(Path("tests/fixtures/s00/events.json").read_text())
    rows = [
        SourceRecord.model_validate({k: v for k, v in r.items() if k in SourceRecord.model_fields})
        for r in original[:2]
    ]
    arrays = {
        name: np.concatenate([record_columns(r)[name] for r in rows]) for name in SCALAR_DTYPES
    }
    for channel in (0, 1):
        arrays[f"Charge_CH{channel}"][:] = [10000, 100000]
        arrays[f"ShortCharge_CH{channel}"][:] = [10000, 100000]
        arrays[f"PulseHeight_CH{channel}"][:] = [150, 250]
    batch = ColumnBatch(fixture.segments[0], 0, 2, arrays)
    acq = acquisition(manifest.files[0])
    artifact = CalibrationArtifact(
        calibration_id="parallel-audit-only",
        input_unit="ADC_sample",
        output_unit="calibrated_MeV",
        status="validated",
        acquisition=acq,
        valid_segment_ids=(batch.segment.segment_id,),
        gain_context_id="synthetic-audit",
        hv_volts=(1400, 1400),
        gain=(1e7, 1e7),
        gain_evidence="synthetic",
        termination_ohm=50,
        adc_divider="2^bits",
        coefficients=(0.001, 0.001),
        coefficient_uncertainties=(0, 0),
        offset_uncertainty=0,
        fit_input_range=(0, 100000),
        valid_output_range=(0, 100000),
        fit_evidence="synthetic",
        uncertainty_method="synthetic",
        validation_evidence="synthetic",
    )
    path = temporary / "calibration.json"
    path.write_text(artifact.to_json())
    ref = CalibrationRef(
        calibration_id=artifact.calibration_id,
        artifact_path=str(path),
        artifact_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        output_unit="calibrated_MeV",
        status="validated",
        valid_segment_ids=(batch.segment.segment_id,),
        evidence="synthetic only",
    )
    selected = config.validated_replace(
        prompt=config.prompt.validated_replace(unit="calibrated_MeV"),
        delayed=config.delayed.validated_replace(unit="calibrated_MeV"),
        multiplicity=config.multiplicity.validated_replace(
            main_like_window=config.multiplicity.main_like_window.validated_replace(
                unit="calibrated_MeV"
            )
        ),
        quality=config.quality.validated_replace(main_min_height_adc=(200, 200)),
        calibrations=(ref,),
    )
    builder = FeatureBuilder(
        acq,
        calibrations=CalibrationStore(
            gain_context_ids={batch.segment.segment_id: "synthetic-audit"}
        ),
    )
    output = builder.build_batch(batch, selected)
    decisions = [builder.build_record(record_from_batch(batch, i), selected) for i in range(2)]
    assert output.columns["main_quality_mask"].tolist() == [0, 0]
    assert output.columns["energy_status"].tolist() == [1, 1]
    assert [e.feature_status for e in decisions] == ["invalid", "valid"]
    quality_probe = {
        "expected": ["main-height-only failure", "calibration-fit-range-only failure"],
        "batch_main_quality_mask": output.columns["main_quality_mask"].tolist(),
        "batch_energy_status": output.columns["energy_status"].tolist(),
        "record_feature_status": [e.feature_status for e in decisions],
        "record_invalid_reasons": [list(e.invalid_reasons) for e in decisions],
        "batch_has_distinct_main_and_calibration_pass": False,
    }
    # A valid S01 hardware-only metadata representation lacks top-level ROOT parameters.
    factory = runpy.run_path("tests/s01/conftest.py")["root_factory"].__wrapped__(temporary)
    root_path, _ = factory(hardware=manifest.files[0].metadata["run_metadata"]["hardware"])
    generated = build_manifest([root_path])
    try:
        acquisition(generated.files[0])
        metadata_probe = {"s01_accepts": True, "s02_accepts": True}
    except (ValueError, KeyError) as error:
        metadata_probe = {
            "s01_accepts": True,
            "s02_accepts": False,
            "error": str(error),
            "available_hardware_keys": sorted(
                generated.files[0].metadata["run_metadata"]["hardware"]
            ),
        }
    # Feature sidecars participate in dependencies, but not AnalysisConfig.fingerprint().
    scoped = FeatureBuilder(
        acq,
        settings=FeatureSettings(
            signal_scopes=(
                SignalScope(
                    channel=2,
                    segment_id=batch.segment.segment_id,
                    start_ns=1,
                    stop_ns=2,
                    reason="synthetic excluded scope",
                ),
            )
        ),
    )
    default = FeatureBuilder(acq)
    normal = default.build_batch(batch, config)
    other = scoped.build_batch(batch, config)
    left = default.dependency_snapshot(batch, config, scalar_dependency_hash="a" * 64)
    right = scoped.dependency_snapshot(batch, config, scalar_dependency_hash="a" * 64)
    assert left != right
    scope_probe = {
        "same_analysis_config_hash": config.fingerprint(),
        "default_signal_ch2": normal.columns["signal_ch2"].tolist(),
        "scoped_signal_ch2": other.columns["signal_ch2"].tolist(),
        "dependencies_differ": left != right,
    }
    return {
        "quality_vs_calibration": quality_probe,
        "metadata_representation": metadata_probe,
        "sidecar_execution_identity": scope_probe,
    }


def main():
    start = time.perf_counter()
    manifest = DatasetManifest.read_json("docs/handoff/S01_artifacts/manifest.json")
    config = AnalysisConfig.read_json("tests/fixtures/s00/config.json")
    # Explicitly illustrative settings; no candidate selection or physical claims.
    snapshot = load_fixture(Path("tests/fixtures/s00"))
    assert snapshot.rows.row_count() == 3 and len(snapshot.diagnostics) == 16
    acquisition_checks = [acquisition(f).fingerprint() for f in manifest.files]
    real = real_interfaces(manifest, config)
    with tempfile.TemporaryDirectory(prefix="ibd-parallel-audit-") as directory:
        semantics = semantic_probes(manifest, config, Path(directory))
    report = {
        "scope": "interface audit; no selection/history/background or new detector results",
        "manifest_hash": manifest.fingerprint(),
        "config_hash": config.fingerprint(),
        "all_58_acquisition_metadata_accepted": len(acquisition_checks) == 58,
        "unique_acquisition_hashes": sorted(set(acquisition_checks)),
        "s05_fixture": {"candidate_rows": 3, "diagnostic_events": 16, "status": "passed"},
        "actual_root_cache_feature_checks": real,
        "semantic_probes": semantics,
        "seconds": time.perf_counter() - start,
    }
    Path("docs/handoff/parallel_stage_check_probe.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
