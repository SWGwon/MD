"""Explicit time-DQ sensitivity; keeps baseline GTIs and cache artifacts unchanged."""

import json
from pathlib import Path

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from ibd_analysis.background.artifacts import load_selection_records, write_json, write_segment
from ibd_analysis.contracts import AnalysisConfig, DatasetManifest, TimeInterval, content_hash
from ibd_analysis.timebase import apply_exclusions

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S04")
S03 = BASE.parent / "S03"


def main():
    manifest = DatasetManifest.read_json(ROOT / "docs/handoff/S01_artifacts/manifest.json")
    source = next(f for f in manifest.files if f.part == 58)
    original = next(s for s in manifest.segments if s.file_id == source.file_id)
    cfg = AnalysisConfig.read_json(S03 / "part58_chunk65537/config.json")
    bg = BackgroundConfig()
    a, prov, evidence = load_selection_records(
        S03 / "part58_chunk65537", source=source, segment=original, config=cfg
    )
    segment = apply_exclusions(
        original,
        bad_intervals=(
            TimeInterval(
                start_ns=1020_000_000_000,
                stop_ns=1380_000_000_000,
                reason=(
                    "S04 sensitivity only: observed high CH2 fraction; cause and DQ cut unvalidated"
                ),
            ),
        ),
    )
    result = analyze_segment(a, segment, cfg, bg)
    result.summary["part"] = 58
    provenance = {
        "original_selection": prov,
        "analysis_segment": segment.model_dump(mode="json"),
        "scope": "explicit hypothetical DQ exclusion; not an approved physics good-time cut",
        "source_selection_hash": content_hash(prov),
        "input_evidence": evidence,
    }
    output = BASE / "part58_explicit_dq_1020_1380"
    write_segment(output / "part58", result, provenance=provenance, input_evidence=evidence)
    report = summarize([result], cfg, bg, provenance=provenance)
    write_json(output / "background.json", report)
    print(
        json.dumps(
            {
                "output": str(output),
                "exposure": report["exposure"],
                "off_time": report["backgrounds"][0],
            }
        )
    )


if __name__ == "__main__":
    main()
