"""Verify final aggregate API against saved full-data counts; no reprocessing."""

import json
from pathlib import Path

from ibd_analysis.background import BackgroundConfig, SegmentBackground, summarize
from ibd_analysis.background.artifacts import write_json
from ibd_analysis.contracts import AnalysisConfig, ExposureSummary
from ibd_analysis.io.cache import sha256_file

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S04")


def main():
    directory = BASE / "day4_final"
    old = json.loads((directory / "background.json").read_text())
    cfg = AnalysisConfig.model_validate(old["config"])
    bg = BackgroundConfig.model_validate(old["background_config"])
    segments = []
    for s in old["segments"]:
        saved = json.loads((directory / f"part{s['part']:02d}" / "segment.json").read_text())
        segments.append(
            SegmentBackground(
                summary=saved["summary"],
                blocks=saved["blocks"],
                exposure=ExposureSummary.model_validate(saved["exposure"]),
                tables={},
            )
        )
    provenance = dict(old["provenance"])
    provenance["source_code_sha256"] = {
        str(p.relative_to(ROOT)): sha256_file(p)
        for base in ("background", "selection")
        for p in sorted((ROOT / "src/ibd_analysis" / base).glob("*.py"))
    }
    provenance["verified_input_result_sha256"] = sha256_file(directory / "background.json")
    result = summarize(segments, cfg, bg, provenance=provenance)
    for key in result.keys() - {"provenance", "execution_id"}:
        assert result[key] == old[key], key
    result["benchmark"] = old["benchmark"]
    write_json(directory / "verified_background.json", result)
    comparisons = {}
    for name, parts in [("parts01_29_58", [1, 29, 58]), ("part58", [58])]:
        subset = [s for s in segments if s.summary["part"] in parts]
        comparisons[name] = summarize(
            subset, cfg, bg, provenance={"parent": result["execution_id"], "parts": parts}
        )
    dq = json.loads((BASE / "part58_explicit_dq_1020_1380/background.json").read_text())
    comparisons["part58_explicit_dq"] = {
        k: dq[k] for k in ("backgrounds", "exposure", "alpha_uncertainty", "provenance")
    }
    write_json(BASE / "comparisons.json", comparisons)
    print(
        json.dumps(
            {
                "path": str(directory / "verified_background.json"),
                "execution_id": result["execution_id"],
                "background_sha256": sha256_file(directory / "verified_background.json"),
                "all_science_fields_identical": True,
            }
        )
    )


if __name__ == "__main__":
    main()
