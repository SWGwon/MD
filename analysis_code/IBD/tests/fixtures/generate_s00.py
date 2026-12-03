"""Deterministic, tiny synthetic contracts. Never reads the real DAY4 dataset."""

import argparse
import hashlib
import json
from pathlib import Path

from ibd_analysis.contracts import (
    AnalysisConfig,
    AnalysisResult,
    CandidatePair,
    ChannelScalars,
    ChannelSignal,
    CutFlag,
    DatasetManifest,
    EnergyWindow,
    EventFeatures,
    ExposureSummary,
    FileFingerprint,
    MeasuredEnergy,
    MultiplicityConfig,
    PairAcceptance,
    QualityFlag,
    Segment,
    SourceEventRef,
    SourceFile,
    TimeInterval,
    UserSetup,
    VetoConfig,
    VetoTag,
    WaveformLookup,
    candidate_pair_id,
    canonical_json,
    content_hash,
    dataset_content_id,
    file_id,
    segment_id,
    validate_config_for_manifest,
    validate_event_context,
    validate_tag_config,
)

DEFAULT_OUTPUT = Path(__file__).parent / "s00"


def generate(output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    config = AnalysisConfig(
        profile_name="synthetic_contract_demo",
        prompt=EnergyWindow(low=2000, high=60000),
        delayed=EnergyWindow(low=10000, high=100000),
        veto=VetoConfig(
            ch2_threshold_adc=30,
            ch3_threshold_adc=30,
            threshold_basis="synthetic example only; not a DAY4 noise calibration",
        ),
        multiplicity=MultiplicityConfig(
            main_like_window=EnergyWindow(low=2000, high=100000),
            before_prompt_ns=200000,
            after_delayed_ns=200000,
        ),
        notes=("All amplitudes/cuts below are development examples; no measured IBD result.",),
    )
    # first/last records delimit each artificial span. EventID and TTT restart in part02.
    descriptions = [
        [
            (0, "quiet"),
            (800000, "ch2_only"),
            (1600000, "ch3_only"),
            (2400000, "unknown"),
            (3200000, "main_and_veto_rail"),
            (4000000, "ambiguous_prompt"),
            (4050000, "ambiguous_delayed_a"),
            (4100000, "ambiguous_delayed_b"),
            (6000000, "negative_charge"),
            (7000000, "nonfinite_charge"),
            (8000000, "quiet"),
        ],
        [
            (0, "quiet"),
            (800000, "clean_prompt"),
            (880000, "clean_delayed"),
            (4000000, "both_veto"),
            (8000000, "quiet"),
        ],
    ]
    files, segments, events, tags, lookups = [], [], [], [], []
    labels = {}
    for part, records in enumerate(descriptions, 1):
        raw_rows = []
        for entry, (local_ns, label) in enumerate(records):
            raw_rows.append(
                {
                    "entry_index": entry,
                    "EventID": entry,
                    "SyncTime_TTT": 1000 + local_ns // 8,
                    "local_ns": local_ns,
                    "scenario": label,
                }
            )
        source_bytes = (
            canonical_json(
                {"kind": "synthetic_virtual_tree", "tree": "phys_tree;2", "records": raw_rows}
            )
            + "\n"
        ).encode()
        name = f"part{part:02d}.source.json"
        (output / name).write_bytes(source_bytes)
        sha = hashlib.sha256(source_bytes).hexdigest()
        fid = file_id(sha)
        sid = segment_id(sha, "phys_tree", 2, 0, len(records))
        files.append(
            SourceFile(
                input_fingerprint=FileFingerprint(
                    path=name, size_bytes=len(source_bytes), verification="full_sha256", sha256=sha
                ),
                file_id=fid,
                part=part,
                run_number=1,
                tree_cycle=2,
                available_tree_cycles=(1, 2),
                entry_count=len(records),
                branches={"EventID": "uint64", "SyncTime_TTT": "uint64"},
                config_hash_verification="absent",
                producer_revision="synthetic-generator-v1",
                metadata={"kind": "synthetic_virtual_tree", "not_root_file": True},
            )
        )
        segment = Segment(
            segment_id=sid,
            file_sha256=sha,
            file_id=fid,
            tree_cycle=2,
            entry_start=0,
            entry_stop=len(records),
            first_ttt=1000,
            last_ttt=1001000,
            elapsed_ns=8000000,
            boundary_reason="dataset_start" if part == 1 else "part_restart",
            good_intervals=(TimeInterval(start_ns=0, stop_ns=8000000, reason="synthetic GTI"),),
        )
        segments.append(segment)
        for entry, (local_ns, label) in enumerate(records):
            source = SourceEventRef.create(sha, 2, entry)
            states = ["no_signal", "no_signal"]
            if label in ("ch2_only", "main_and_veto_rail"):
                states[0] = "signal"
            elif label == "ch3_only":
                states[1] = "signal"
            elif label == "unknown":
                states[0] = "unobserved"
            elif label == "both_veto":
                states = ["signal", "signal"]
            # Hand-assigned truth, independent from observed_or implementation.
            truth = {
                "ch2_only": "true",
                "ch3_only": "true",
                "main_and_veto_rail": "true",
                "both_veto": "true",
                "unknown": "unknown",
            }.get(label, "false")
            signals = tuple(
                ChannelSignal(channel=c, state=state, threshold_adc=30, reason=f"synthetic {label}")
                for c, state in zip((2, 3), states, strict=True)
            )
            channels = []
            for ch in range(4):
                missing = ch == 2 and label == "unknown"
                rail = ch in (0, 2) and label == "main_and_veto_rail"
                negative = ch == 0 and label == "negative_charge"
                nonfinite = ch == 0 and label == "nonfinite_charge"
                height = 7999 if rail else (80 if ch >= 2 and states[ch - 2] == "signal" else 10)
                if ch < 2 and not rail:
                    height = 150
                channels.append(
                    ChannelScalars(
                        channel=ch,
                        status="unobserved" if missing else "invalid" if nonfinite else "valid",
                        charge_adc_sample=None
                        if missing or nonfinite
                        else -11000
                        if negative
                        else 10000,
                        short_charge_adc_sample=None
                        if missing or nonfinite
                        else -11000
                        if negative
                        else 10000,
                        height_adc=None if missing else height,
                        baseline_adc=None if missing else 8000,
                        peak_time_ns=None if missing else 1000,
                        qc_mask=int(QualityFlag.ADC_RAIL_PROXY)
                        if rail
                        else (
                            int(QualityFlag.NONFINITE)
                            if nonfinite
                            else int(QualityFlag.NONPOSITIVE_CHARGE)
                            if negative
                            else 0
                        ),
                        reason="source Charge was NaN; JSON null; original remains in raw cache"
                        if nonfinite
                        else "channel not recorded"
                        if missing
                        else None,
                    )
                )
            invalid = label in ("negative_charge", "nonfinite_charge", "main_and_veto_rail")
            event = EventFeatures(
                source=source,
                segment_id=sid,
                event_id=entry,
                board_event_counter=entry,
                run_number=1,
                ttt=1000 + local_ns // 8,
                local_ns=local_ns,
                channel_mask=11 if label == "unknown" else 15,
                record_length_samples=1030,
                channels=tuple(channels),
                feature_config_hash=content_hash(
                    {
                        "dsp": config.dsp.model_dump(mode="json"),
                        "quality": config.quality.model_dump(mode="json"),
                        "veto": config.veto.model_dump(mode="json"),
                        "feature_version": "fixture-v1",
                    }
                ),
                qsum_adc_sample=None
                if label == "nonfinite_charge"
                else (-1000 if label == "negative_charge" else 20000),
                asymmetry=None if label in ("negative_charge", "nonfinite_charge") else 0,
                main_peak_difference_ns=0,
                main_quality_mask=channels[0].qc_mask,
                feature_status="invalid" if invalid else "valid",
                invalid_reasons=(f"synthetic {label}",) if invalid else (),
                energy=MeasuredEnergy(
                    value=None
                    if label == "nonfinite_charge"
                    else (-1000 if label == "negative_charge" else 20000),
                    unit="ADC_sample",
                    status="invalid" if invalid else "valid",
                    reason=f"synthetic {label}" if invalid else None,
                ),
                veto_signals=signals,
            )
            validate_event_context(event, segment)
            events.append(event)
            labels[f"part{part:02d}:{label}"] = source.source_id
            tag = VetoTag(
                source=source,
                segment_id=sid,
                local_ns=local_ns,
                ch2=signals[0],
                ch3=signals[1],
                state=truth,
                mode=config.veto.mode,
                algorithm_version="hand_assigned_fixture_v1",
                veto_config_hash=config.veto.fingerprint(),
            )
            validate_tag_config(tag, config)
            tags.append(tag)
            lookup = WaveformLookup(
                source=source,
                lookup_id="lookup:v1:"
                + content_hash(["waveform-lookup", 1, source.source_id, "raw", None, None]),
                status="missing",
                kind="raw",
                artifact=None,
                record_index=None,
                reason="synthetic scalar fixture has no waveform",
            )
            lookups.append(lookup)
    manifest = DatasetManifest(
        dataset_id=dataset_content_id(tuple(files)),
        kind="synthetic",
        files=tuple(files),
        segments=tuple(segments),
        user_setup=UserSetup(provenance="synthetic", evidence=("S00 fixture",)),
        warnings=("Not DAY4 measurements; source JSON is a virtual tree fixture.",),
    )
    validate_config_for_manifest(config, manifest)
    event_map = {e.source.source_id: e for e in events}
    pairs = []
    pair_specs = [
        ("part01:ambiguous_prompt", "part01:ambiguous_delayed_a", True),
        ("part01:ambiguous_prompt", "part01:ambiguous_delayed_b", True),
        ("part02:clean_prompt", "part02:clean_delayed", False),
    ]
    for p_label, d_label, ambiguous in pair_specs:
        p, d = event_map[labels[p_label]], event_map[labels[d_label]]
        energy = MeasuredEnergy(value=20000, unit="ADC_sample", status="valid")
        pairs.append(
            CandidatePair(
                pair_id=candidate_pair_id(p.source.source_id, d.source.source_id),
                segment_id=p.segment_id,
                prompt=p.source,
                delayed=d.source,
                prompt_local_ns=p.local_ns,
                delayed_local_ns=d.local_ns,
                dt_ns=d.local_ns - p.local_ns,
                prompt_qsum_adc_sample=20000,
                delayed_qsum_adc_sample=20000,
                prompt_energy=energy,
                delayed_energy=energy,
                prompt_tag="false",
                delayed_tag="false",
                context="complete",
                multiplicity_extra_count=1 if ambiguous else 0,
                shares_event=ambiguous,
                evaluated_mask=(1 << 12) - 1,
                failed_mask=int(CutFlag.MULTIPLICITY | CutFlag.SHARED_EVENT) if ambiguous else 0,
                selection_state="rejected" if ambiguous else "accepted",
                config_hash=config.fingerprint(),
            )
        )
    # Unevaluated whole-population accounting is intentionally not invented.
    exposure = ExposureSummary(
        segment_ids=tuple(s.segment_id for s in segments),
        elapsed_observed_s=0.016,
        good_time_s=0.016,
        observed_veto_excluded_s=0,
        analysis_exposure_s=0.016,
        analysis_exposure_definition=(
            "synthetic span; zero-duration veto windows; pair acceptance separate"
        ),
        pair_acceptance=PairAcceptance(
            status="unvalidated", definition="S03/S04 will evaluate boundaries"
        ),
    )
    result = AnalysisResult(
        result_kind="synthetic_fixture",
        result_label="synthetic development fixture",
        status="preview",
        manifest_hash=manifest.fingerprint(),
        config_hash=config.fingerprint(),
        config=config,
        code_revision="s00-synthetic-generator-v1",
        algorithm_versions={"fixture": "1"},
        candidate_count=len(pairs),
        candidates=tuple(pairs),
        exposure=exposure,
        completed_stages=("fixture_serialization",),
        warnings=(
            "Three hand-assigned example rows, not an exhaustive pair search or measured cutflow.",
        ),
    )
    result.validate_manifest(manifest)
    artifacts = {
        "config.json": config,
        "manifest.json": manifest,
        "result.json": result,
        "events.json": [e.model_dump(mode="json") for e in events],
        "tags.json": [t.model_dump(mode="json") for t in tags],
        "waveform_lookups.json": [w.model_dump(mode="json") for w in lookups],
        "expected.json": {
            "labels": labels,
            "event_count": 16,
            "segment_count": 2,
            "tag_counts": {"true": 4, "false": 11, "unknown": 1},
            "example_dt_ns": [50000, 100000, 80000],
            "pair_rows_are_exhaustive": False,
        },
    }
    for name, value in artifacts.items():
        (output / name).write_text(canonical_json(value) + "\n", encoding="utf-8")
    return {
        "config_hash": config.fingerprint(),
        "manifest_hash": manifest.fingerprint(),
        "source_sha256": [f.input_fingerprint.sha256 for f in files],
        "event_count": len(events),
        "example_pair_count": len(pairs),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    print(json.dumps(generate(parser.parse_args().output), indent=2))
