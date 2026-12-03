#!/usr/bin/env python3
"""Assemble the closed optical-systematics studies into one auditable report.

This layer does not rerun RAT or the ROOT shape analyzer.  It verifies the
component reports, references every production ROOT and runtime sidecar by
SHA-256, normalizes the true-15-mV trigger checks, and copies only compact
publication figures/tables into the final report directory.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
RESULTS = REPO_ROOT / "results/data_mc/systematics"

DEFAULT_PHASE2 = RESULTS / "phase2_r_abs_6000evt/phase2_report"
DEFAULT_CANDIDATES = RESULTS / "final_candidates_combined_20000evt/candidate_report"
DEFAULT_SPATIAL = RESULTS / "spatial_dry_combined_6000evt/spatial_report"
DEFAULT_N_TRIGGER = RESULTS / "final_candidates_20000evt/trigger_nominal_r060_l1/trigger_emulation.json"
DEFAULT_N_VALIDATION = RESULTS / "final_candidates_20000evt/trigger_nominal_r060_l1/validation.json"
DEFAULT_H_TRIGGER = RESULTS / "final_candidates_20000evt/trigger_h_r068_l0p25/trigger_emulation.json"
DEFAULT_H_VALIDATION = RESULTS / "final_candidates_20000evt/trigger_h_r068_l0p25/validation.json"
DEFAULT_D_TRIGGER = RESULTS / "final_candidate_dry090_20000evt/trigger/trigger_emulation.json"
DEFAULT_D_VALIDATION = RESULTS / "final_candidate_dry090_20000evt/trigger/validation.json"
DEFAULT_X_TRIGGER = RESULTS / "final_candidate_xp50_20000evt/trigger/trigger_emulation.json"
DEFAULT_X_VALIDATION = RESULTS / "final_candidate_xp50_20000evt/trigger/validation.json"
DEFAULT_OUTPUT = RESULTS / "final_integrated_report_20260819"


FIGURES = (
    ("phase2", "phase2_heatmaps", "figure_1_phase2_heatmaps"),
    ("candidates", "highstat_response_transfer_summary", "figure_2_highstat_response_transfer"),
    ("candidates", "highstat_candidate_overlays", "figure_3_highstat_candidate_overlays"),
    ("spatial", "spatial_dry_response_summary", "figure_4_spatial_dry_response"),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the final integrated MC/data optical-systematics report"
    )
    parser.add_argument("--phase2-report", type=Path, default=DEFAULT_PHASE2)
    parser.add_argument("--candidate-report", type=Path, default=DEFAULT_CANDIDATES)
    parser.add_argument("--spatial-report", type=Path, default=DEFAULT_SPATIAL)
    parser.add_argument("--nominal-trigger", type=Path, default=DEFAULT_N_TRIGGER)
    parser.add_argument("--nominal-validation", type=Path, default=DEFAULT_N_VALIDATION)
    parser.add_argument("--high-r-trigger", type=Path, default=DEFAULT_H_TRIGGER)
    parser.add_argument("--high-r-validation", type=Path, default=DEFAULT_H_VALIDATION)
    parser.add_argument("--dry-trigger", type=Path, default=DEFAULT_D_TRIGGER)
    parser.add_argument("--dry-validation", type=Path, default=DEFAULT_D_VALIDATION)
    parser.add_argument("--xp50-trigger", type=Path, default=DEFAULT_X_TRIGGER)
    parser.add_argument("--xp50-validation", type=Path, default=DEFAULT_X_VALIDATION)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def load_json(path: Path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path: Path, payload) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def hash_record(path: Path) -> dict:
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"required provenance file is missing: {path}")
    return {
        "path": str(path),
        "size_bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def verify_hash_record(record: dict, context: str) -> dict:
    path = Path(record["path"]).resolve()
    actual = hash_record(path)
    if actual["sha256"] != record["sha256"]:
        raise ValueError(f"{context} checksum mismatch: {path}")
    if "size_bytes" in record and actual["size_bytes"] != int(record["size_bytes"]):
        raise ValueError(f"{context} size mismatch: {path}")
    return actual


def verify_component(name: str, directory: Path) -> tuple[dict, dict]:
    provenance_path = (directory / "REPORT_PROVENANCE.json").resolve()
    provenance = load_json(provenance_path)
    verified = {}
    for key in ("input_hashes", "verified_root_outputs", "artifact_hashes"):
        records = provenance.get(key)
        if not isinstance(records, list):
            raise ValueError(f"{name} provenance lacks {key}")
        verified[key] = [verify_hash_record(record, f"{name}/{key}") for record in records]
    return provenance, {
        "path": str(provenance_path),
        "sha256": sha256(provenance_path),
        "input_count": len(verified["input_hashes"]),
        "root_count": len(verified["verified_root_outputs"]),
        "artifact_count": len(verified["artifact_hashes"]),
        "all_recorded_hashes_verified": True,
    }


def deduplicate(records: list[dict]) -> list[dict]:
    by_path: dict[str, dict] = {}
    for record in records:
        path = str(Path(record["path"]).resolve())
        normalized = dict(record)
        normalized["path"] = path
        old = by_path.get(path)
        if old and old["sha256"] != normalized["sha256"]:
            raise ValueError(f"conflicting checksums recorded for {path}")
        by_path[path] = normalized
    return [by_path[path] for path in sorted(by_path)]


def artifact_map(provenance: dict) -> dict[str, dict]:
    return {Path(record["path"]).name: record for record in provenance["artifact_hashes"]}


def checked_copy(source: Path, destination: Path, expected_sha: str | None = None) -> dict:
    source = source.resolve()
    actual = sha256(source)
    if expected_sha is not None and actual != expected_sha:
        raise ValueError(f"source artifact changed after component report: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    copied = hash_record(destination)
    if copied["sha256"] != actual:
        raise ValueError(f"copy checksum mismatch: {destination}")
    return copied


def read_tsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def write_tsv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"cannot write empty table: {path}")
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def highstat_rows(candidate_path: Path, spatial_path: Path) -> list[dict]:
    candidate_rows = read_tsv(candidate_path)
    result = []
    for row in candidate_rows:
        result.append(
            {
                "marker": row["marker"],
                "model_id": row["model_id"],
                "configuration": row["label"],
                "events_per_source": 20000,
                "response_factor_s": float(row["response_factor"]),
                "raw_cs_data_over_mc": float(row["raw_p90_ratio"]),
                "raw_cs_ratio_low95": float(row["raw_p90_low95"]),
                "raw_cs_ratio_high95": float(row["raw_p90_high95"]),
                "tight_absolute_gate": bool(int(row["absolute_pass"])),
                "co_quantile_rms_percent": float(row["co_quantile_rms_percent"]),
                "co_p90_residual_percent": float(row["co_p90_residual_percent"]),
                "co_js_nats": float(row["co_js"]),
            }
        )
    xp50 = [
        row for row in read_tsv(spatial_path)
        if row["sample"] == "xp50_20k" and int(row["events"]) >= 15000
    ]
    if len(xp50) != 1:
        raise ValueError(f"expected one x=+50 high-stat record; found {len(xp50)}")
    row = xp50[0]
    s = float(row["response_factor"])
    raw = float(row["raw_cs_data_over_mc"])
    result.append(
        {
            "marker": "X",
            "model_id": row["model_id"],
            "configuration": "Source x=+50 mm, wet=dry R=0.60, attenuation x1",
            "events_per_source": int(row["events"]),
            "response_factor_s": s,
            "raw_cs_data_over_mc": raw,
            "raw_cs_ratio_low95": "",
            "raw_cs_ratio_high95": "",
            "tight_absolute_gate": abs(s - 1.0) <= 0.10 and abs(raw - 1.0) <= 0.10,
            "co_quantile_rms_percent": float(row["co_quantile_rms_percent"]),
            "co_p90_residual_percent": float(row["co_q90_residual_percent"]),
            "co_js_nats": float(row["co_js"]),
        }
    )
    return result


def trigger_record(candidate: str, source: str, document: dict, sample: str) -> dict:
    try:
        mode = document["samples"][sample]["modes"]["true_15mV"]
    except KeyError as error:
        raise ValueError(f"trigger sample {sample} lacks true_15mV") from error
    acceptance = list(map(float, mode["acceptance_nonzero_clock_phase_range"]))
    shift = list(map(float, mode["p90_shift_fraction_clock_phase_range"]))
    if len(acceptance) != 2 or len(shift) != 2:
        raise ValueError(f"malformed trigger phase range for {sample}")
    return {
        "candidate": candidate,
        "source": source,
        "acceptance_low_percent": 100.0 * acceptance[0],
        "acceptance_high_percent": 100.0 * acceptance[1],
        "p90_shift_low_percent": 100.0 * shift[0],
        "p90_shift_high_percent": 100.0 * shift[1],
        "threshold_mV": float(mode["threshold_ch0_mV"]),
    }


def trigger_rows(nominal: dict, high_r: dict, dry: dict, xp50: dict) -> list[dict]:
    return [
        trigger_record("N: nominal R=.60,Lx1", "Cs137", nominal, "Cs137"),
        trigger_record("N: nominal R=.60,Lx1", "Co60", nominal, "Co60"),
        trigger_record("H: R=.68,Lx.25", "Cs137", high_r, "Cs137"),
        trigger_record("H: R=.68,Lx.25", "Co60", high_r, "Co60"),
        trigger_record("D: wet=.60,dry=.90", "Cs137", dry, "Cs137"),
        trigger_record("D: wet=.60,dry=.90", "Co60", dry, "Co60"),
        trigger_record("X: source x=+50 mm", "Cs137", xp50, "Cs137"),
        trigger_record("X: source x=+50 mm", "Co60", xp50, "Co60"),
    ]


def markdown_highstat(rows: list[dict]) -> list[str]:
    lines = [
        "| ID | Configuration | s | Raw Cs data/MC | Co q-RMS | Co P90 residual | ±10% gate |",
        "|:--:|---|---:|---:|---:|---:|:---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['marker']} | {row['configuration']} | {row['response_factor_s']:.3f} | "
            f"{row['raw_cs_data_over_mc']:.3f} | {row['co_quantile_rms_percent']:.1f}% | "
            f"{row['co_p90_residual_percent']:+.1f}% | "
            f"{'pass' if row['tight_absolute_gate'] else 'fail'} |"
        )
    return lines


def markdown_trigger(rows: list[dict]) -> list[str]:
    lines = [
        "| Candidate | Source | Nonzero-event acceptance over clock phase | P90 shift |",
        "|---|---|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['candidate']} | {row['source']} | "
            f"{row['acceptance_low_percent']:.2f}--{row['acceptance_high_percent']:.2f}% | "
            f"{row['p90_shift_low_percent']:+.2f}--{row['p90_shift_high_percent']:+.2f}% |"
        )
    return lines


def run_inventory(input_records: list[dict]) -> dict:
    manifests = []
    summaries = []
    runs_by_output = {}
    for record in input_records:
        path = Path(record["path"])
        if path.name != "run_manifest.json":
            continue
        document = load_json(path)
        runs = document.get("runs")
        if not isinstance(runs, list):
            continue
        manifests.append(hash_record(path))
        summary = path.parent / "summary.json"
        if not summary.is_file():
            raise ValueError(f"production summary is missing beside {path}")
        summaries.append(hash_record(summary))
        for run in runs:
            output = str(Path(run["output"]).resolve())
            runs_by_output[output] = run
    worker_seeds = set()
    for run in runs_by_output.values():
        first = int(run["seed"])
        last = int(run.get("seed_last_worker", first))
        worker_seeds.update(range(first, last + 1))
    return {
        "study_manifest_count": len(deduplicate(manifests)),
        "source_run_count": len(runs_by_output),
        "events_total": sum(int(run.get("events", 0)) for run in runs_by_output.values()),
        "unique_worker_seed_count": len(worker_seeds),
        "run_manifests": deduplicate(manifests),
        "production_summaries": deduplicate(summaries),
    }


def runtime_sidecars(root_records: list[dict]) -> list[dict]:
    records = []
    for root in root_records:
        root_path = Path(root["path"])
        for suffix, kind in ((".manifest.json", "parallel_run_manifest"),
                             (".validation.json", "root_validation")):
            path = root_path.with_suffix(suffix)
            record = hash_record(path)
            record["kind"] = kind
            record["root_output"] = str(root_path)
            records.append(record)
    return deduplicate(records)


def write_results(path: Path, highstat: list[dict], triggers: list[dict], inventory: dict) -> None:
    lines = [
        "# Final MC/data optical-systematics report",
        "",
        "## 결론: 현재 데이터에는 유일한 optical 해가 없습니다",
        "",
        "새 측정 없이 가능한 systematic MC 비교를 닫았습니다. PTFE 반사율, Gd-LS 흡수길이, "
        "dry/wet surface, source x, PMT/channel 상대응답이 서로 보상하므로 한 점을 물성 측정값처럼 "
        "선택하면 안 됩니다. 결과는 **optical-response ridge**와 **source-coordinate nuisance**의 "
        "두 층으로 유지해야 합니다.",
        "",
        "## 1. Phase-2 28-point grid",
        "",
        "R×Gd-LS attenuation heatmap은 여러 조합이 비슷한 Cs absolute response와 Co transfer를 "
        "만드는 ridge를 보입니다. 대표점 B(R=.56,L×2), N(.60,×1), S(.62,×2), "
        "H(.68,×.25)는 서로 다른 균형점이며 unique best가 아닙니다.",
        "",
        "![Phase-2 heatmaps](figure_1_phase2_heatmaps.png)",
        "",
        "## 2. 모든 high-stat 후보 (20k events/source)",
        "",
        *markdown_highstat(highstat),
        "",
        "Raw Cs P90의 최근접점은 R(R=.60,L×2), T(.62,×1), D(wet=.60,dry=.90,×1)의 "
        "**정확한 3-way tie**입니다(모두 data/MC=1.00114082646; integer-P90 해상도로 분리 불가). "
        "Shape-fit s는 B가 1에 가장 가깝고, s와 raw를 함께 본 joint absolute 균형은 N, "
        "±10% gate 안 Co quantile transfer는 H가 가장 작습니다. D는 유효 calibration 후보이나 "
        "PTFE 제품 반사율 측정값이 아닙니다. 따라서 어느 기준에서도 단일 물리 파라미터 해를 "
        "선언하지 않습니다.",
        "",
        "![High-stat response transfer](figure_2_highstat_response_transfer.png)",
        "",
        "![High-stat spectra](figure_3_highstat_candidate_overlays.png)",
        "",
        "## 3. Dry surface와 source-position",
        "",
        "동일한 데이터가 두 가설을 허용합니다.",
        "",
        "1. **가설 A — source가 중앙:** wet/dry response 차이와 함께 PMT PDE/collection 또는 "
        "channel gain에 약 20--25% 상대차가 필요합니다.",
        "2. **가설 B — PMT 응답이 같음:** equal R=.60에서 effective source x≈+43--50 mm가 "
        "total P90와 CH1/CH0를 함께 설명합니다. x=+50 mm high-stat의 PMT1/0 mean은 "
        "Cs/Co 약 .772/.774이고 analyzer P90 ratio는 .759/.775입니다.",
        "",
        "실제 source 위치와 CH0/CH1↔물리 PMT mapping 메타데이터 없이 A/B를 선택하지 "
        "않습니다. 이 nuisance를 PTFE나 attenuation에 흡수시키면 optical calibration이 "
        "편향됩니다.",
        "",
        "![Spatial and dry response](figure_4_spatial_dry_response.png)",
        "",
        "### P90 estimator 표기",
        "",
        "Shape analyzer의 실데이터 anchor는 Cs/Co 51.058/115.513 NPE, production raw-scan의 "
        "0.5-NPE binned anchor는 51.062/115.990 NPE입니다. 최대 0.5 NPE 이내의 "
        "estimator/binning 차이이며 같은 추정량인 것처럼 덮어쓰지 않았습니다.",
        "",
        "## 4. 15 mV trigger sensitivity",
        "",
        *markdown_trigger(triggers),
        "",
        "True-15-mV 가정에서는 nonzero MC event의 약 95.5--98.2%가 통과하고 P90 변화는 "
        "Cs 0%, Co 최대 약 +0.87%입니다. 따라서 관측된 약 3배 MC/data 차이를 15 mV "
        "threshold만으로 설명할 수 없습니다. 단, 이 결과는 H6527 전용 pulse/SPE 측정값이 "
        "없어 generic RAT PMTPULSE/PMTCHARGE를 쓴 provisional sensitivity diagnostic입니다. "
        "noise, cable/front-end bandwidth, discriminator hysteresis/dead time은 포함되지 않았습니다.",
        "",
        "## 5. 재현성과 범위",
        "",
        f"이 보고서는 `{inventory['study_manifest_count']}`개 production study, "
        f"`{inventory['source_run_count']}`개 source run, 총 `{inventory['events_total']:,}` event, "
        f"`{inventory['unique_worker_seed_count']:,}`개 worker seed를 연결합니다. "
        "원시 ROOT는 복제하지 않았고 원본 경로·SHA-256, 각 parallel-run manifest와 ROOT "
        "validation JSON의 SHA-256을 `AGGREGATE_PROVENANCE.json`에 기록했습니다.",
        "",
        "- `HIGHSTAT_SUMMARY.tsv`: B/N/S/H/R/T/D/X exact metrics",
        "- `trigger_15mV.tsv` 및 `trigger_15mV_summary.json`: clock-phase 범위",
        "- `PHASE2_RESULTS.md`, `CANDIDATE_RESULTS.md`, `SPATIAL_RESULTS.md`: component 상세",
        "- PDF는 동일 그림의 vector 원본, PNG는 빠른 검토용",
        "",
        "현재 데이터만으로 더 할 수 있는 정직한 결론은 두 가설을 나란히 유지하고 nuisance를 "
        "profile하는 것입니다. source placement/CH mapping 기록이 확인되기 전에는 둘 중 하나를 "
        "최종 detector optical calibration으로 고르지 않습니다.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    args = parse_args()
    component_dirs = {
        "phase2": args.phase2_report.resolve(),
        "candidates": args.candidate_report.resolve(),
        "spatial": args.spatial_report.resolve(),
    }
    args.output_dir = args.output_dir.resolve()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    provenances = {}
    component_records = {}
    for name, directory in component_dirs.items():
        provenances[name], component_records[name] = verify_component(name, directory)

    copied_artifacts = []
    result_names = {
        "phase2": "PHASE2_RESULTS.md",
        "candidates": "CANDIDATE_RESULTS.md",
        "spatial": "SPATIAL_RESULTS.md",
    }
    for name, output_name in result_names.items():
        records = artifact_map(provenances[name])
        source = component_dirs[name] / "RESULTS.md"
        copied_artifacts.append(
            checked_copy(source, args.output_dir / output_name, records["RESULTS.md"]["sha256"])
        )
    for component, source_stem, destination_stem in FIGURES:
        records = artifact_map(provenances[component])
        for extension in ("pdf", "png"):
            source_name = f"{source_stem}.{extension}"
            copied_artifacts.append(
                checked_copy(
                    component_dirs[component] / source_name,
                    args.output_dir / f"{destination_stem}.{extension}",
                    records[source_name]["sha256"],
                )
            )

    candidate_metrics = component_dirs["candidates"] / "candidate_metrics.tsv"
    spatial_metrics = component_dirs["spatial"] / "spatial_metrics.tsv"
    highstat = highstat_rows(candidate_metrics, spatial_metrics)
    highstat_path = args.output_dir / "HIGHSTAT_SUMMARY.tsv"
    write_tsv(highstat_path, highstat)

    trigger_paths = [
        args.nominal_trigger.resolve(), args.nominal_validation.resolve(),
        args.high_r_trigger.resolve(), args.high_r_validation.resolve(),
        args.dry_trigger.resolve(), args.dry_validation.resolve(),
        args.xp50_trigger.resolve(), args.xp50_validation.resolve(),
    ]
    trigger_hashes = [hash_record(path) for path in trigger_paths]
    for validation in (args.nominal_validation, args.high_r_validation,
                       args.dry_validation, args.xp50_validation):
        document = load_json(validation)
        if document.get("status") != "pass" or int(document.get("checks_failed", 1)) != 0:
            raise ValueError(f"trigger validation did not pass: {validation}")
    nominal = load_json(args.nominal_trigger)
    high_r = load_json(args.high_r_trigger)
    dry = load_json(args.dry_trigger)
    xp50 = load_json(args.xp50_trigger)
    triggers = trigger_rows(nominal, high_r, dry, xp50)
    trigger_table = args.output_dir / "trigger_15mV.tsv"
    write_tsv(trigger_table, triggers)
    trigger_summary = args.output_dir / "trigger_15mV_summary.json"
    write_json(
        trigger_summary,
        {
            "schema_version": 1,
            "analysis_status": nominal.get("analysis_status"),
            "threshold_mode": "true_15mV",
            "generic_rat_fallback_model": nominal.get("generic_rat_fallback_model"),
            "limitations": nominal.get("limitations", []),
            "records": triggers,
            "source_hashes": trigger_hashes,
        },
    )

    input_records = deduplicate(
        [record for provenance in provenances.values() for record in provenance["input_hashes"]]
    )
    root_records = deduplicate(
        [record for provenance in provenances.values()
         for record in provenance["verified_root_outputs"]]
    )
    sidecars = runtime_sidecars(root_records)
    inventory = run_inventory(input_records)
    if inventory["source_run_count"] != len(root_records):
        raise ValueError(
            f"run inventory/root count mismatch: {inventory['source_run_count']} vs {len(root_records)}"
        )

    results_path = args.output_dir / "RESULTS.md"
    write_results(results_path, highstat, triggers, inventory)
    final_paths = [
        *(Path(record["path"]) for record in copied_artifacts),
        highstat_path,
        trigger_table,
        trigger_summary,
        results_path,
    ]
    final_artifacts = [hash_record(path) for path in sorted(set(final_paths))]
    aggregate = {
        "schema_version": 1,
        "scope": "closed MC/data optical-systematics report; no new detector data",
        "claims": {
            "unique_optical_solution_claimed": False,
            "raw_p90_three_way_tie": [
                "phase2_absolute_top_r060_l2",
                "phase2_absolute_second_r062_l1",
                "wet060_dry090_l1",
            ],
            "source_pmt_hypothesis_selected": False,
            "trigger_model_validated_h6527_electronics": False,
        },
        "verification_policy": {
            "component_hash_records_recomputed": True,
            "production_root_hashes_recomputed": True,
            "runtime_parallel_manifests_and_root_validations_hashed": True,
            "raw_root_outputs_copied_into_report": False,
        },
        "component_reports": component_records,
        "inventory": inventory,
        "deduplicated_component_inputs": input_records,
        "verified_root_outputs": root_records,
        "runtime_sidecar_hashes": sidecars,
        "trigger_source_hashes": trigger_hashes,
        "report_generator": hash_record(Path(__file__)),
        "artifact_hashes": final_artifacts,
    }
    write_json(args.output_dir / "AGGREGATE_PROVENANCE.json", aggregate)
    print(f"Components verified: {len(component_records)}")
    print(f"Production studies/runs/events: {inventory['study_manifest_count']}/"
          f"{inventory['source_run_count']}/{inventory['events_total']}")
    print(f"Runtime sidecars hashed: {len(sidecars)}")
    print("Unique optical/source-coordinate solution: none")
    print(f"Final report: {args.output_dir}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
