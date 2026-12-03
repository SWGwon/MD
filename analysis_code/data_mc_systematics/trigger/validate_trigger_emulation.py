#!/usr/bin/env python3
"""Validate the provisional trigger-emulation JSON/TSV pair and record hashes."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import pathlib
import sys
from typing import Any


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def record(path: pathlib.Path) -> dict[str, Any]:
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def close(left: float, right: float, tolerance: float = 1.0e-12) -> bool:
    return math.isclose(left, right, rel_tol=tolerance, abs_tol=tolerance)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True, type=pathlib.Path)
    parser.add_argument("--tsv", required=True, type=pathlib.Path)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    checks: list[dict[str, Any]] = []

    def check(name: str, condition: bool, detail: str = "") -> None:
        checks.append({"name": name, "pass": bool(condition), "detail": detail})

    with args.json.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    with args.tsv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))

    check("schema_version", payload.get("schema_version") == 1)
    status = str(payload.get("analysis_status", "")).lower()
    model = payload.get("generic_rat_fallback_model", {})
    check("provisional_label", "provisional" in status)
    check(
        "generic_h6527_fallback_label",
        "generic rat default" in str(model.get("pulse_table_status", "")).lower()
        and "h6527" in str(model.get("pulse_table_status", "")).lower(),
    )

    daq = payload["daq_semantics"]
    lsb = float(daq["adc_mV_per_count"])
    check("adc_lsb", close(lsb, 2000.0 / 16384.0))
    check("negative_or_logic", daq["polarity"] == "negative" and "OR" in daq["channel_logic"])

    modes = payload["threshold_modes"]
    true_mode = modes["true_15mV"]
    expected_counts = round(float(true_mode["requested_depth_mV"]) / lsb)
    check("true_threshold_adc_rounding", int(true_mode["rounded_drop_counts"]) == expected_counts)
    check(
        "true_threshold_boundary",
        close(float(true_mode["effective_rounding_boundary_mV"]), (expected_counts - 0.5) * lsb),
    )
    archived = modes["archived_gui_register_effective"]
    for channel in (0, 1):
        expected = (
            float(archived[f"median_baseline_ch{channel}_adc"])
            - int(archived[f"register_ch{channel}"])
        ) * lsb
        check(
            f"archived_threshold_formula_ch{channel}",
            close(float(archived[f"effective_depth_ch{channel}_mV"]), expected),
        )
    check("archived_provenance_warning", "not asserted" in archived["provenance_warning"])

    indexed_rows = {(row["sample"], row["mode"], float(row["phase_ns"])): row for row in rows}
    expected_rows = 0
    input_records: dict[str, Any] = {}
    for sample, sample_payload in payload["samples"].items():
        entries = int(sample_payload["generated_entries"])
        nonzero = int(sample_payload["mcpecount_gt_zero_entries"])
        evaluable = int(sample_payload["evaluable_nonzero_entries"])
        malformed = int(sample_payload["malformed_entries"])
        check(f"{sample}_entry_order", 0 <= evaluable <= nonzero <= entries)
        check(f"{sample}_malformed_accounting", evaluable + malformed == nonzero)
        input_path = pathlib.Path(sample_payload["path"])
        check(f"{sample}_input_exists", input_path.is_file(), str(input_path))
        if input_path.is_file():
            input_records[sample] = record(input_path)
        baseline_p90 = float(sample_payload["untriggered_nonzero_npe_quantiles"]["p90"])
        for mode_name, mode_payload in sample_payload["modes"].items():
            phase_results = mode_payload["phase_results"]
            expected_rows += len(phase_results)
            acceptances = []
            shifts = []
            for phase in phase_results:
                phase_ns = float(phase["phase_ns"])
                key = (sample, mode_name, phase_ns)
                check(f"tsv_row_{sample}_{mode_name}_{phase_ns}", key in indexed_rows)
                passed = int(phase["passed_entries"])
                check(f"pass_bounds_{sample}_{mode_name}_{phase_ns}", 0 <= passed <= evaluable)
                expected_acceptance = passed / nonzero if nonzero else 0.0
                expected_all = passed / entries if entries else 0.0
                check(
                    f"acceptance_nonzero_{sample}_{mode_name}_{phase_ns}",
                    close(float(phase["acceptance_nonzero"]), expected_acceptance),
                )
                check(
                    f"acceptance_all_{sample}_{mode_name}_{phase_ns}",
                    close(float(phase["acceptance_all"]), expected_all),
                )
                p90 = float(phase["npe_quantiles"]["p90"])
                expected_shift = p90 / baseline_p90 - 1.0 if baseline_p90 else 0.0
                check(
                    f"p90_shift_{sample}_{mode_name}_{phase_ns}",
                    close(float(phase["p90_shift_fraction_vs_untriggered_nonzero"]), expected_shift),
                )
                acceptances.append(float(phase["acceptance_nonzero"]))
                shifts.append(float(phase["p90_shift_fraction_vs_untriggered_nonzero"]))
                if key in indexed_rows:
                    row = indexed_rows[key]
                    check(
                        f"tsv_pass_{sample}_{mode_name}_{phase_ns}",
                        int(row["passed_entries"]) == passed,
                    )
                    check(
                        f"tsv_acceptance_{sample}_{mode_name}_{phase_ns}",
                        close(float(row["acceptance_nonzero"]), expected_acceptance),
                    )
                    check(
                        f"tsv_p90_{sample}_{mode_name}_{phase_ns}",
                        close(float(row["triggered_p90"]), p90),
                    )
            check(
                f"acceptance_range_{sample}_{mode_name}",
                all(
                    close(a, b)
                    for a, b in zip(
                        mode_payload["acceptance_nonzero_clock_phase_range"],
                        (min(acceptances), max(acceptances)),
                    )
                ),
            )
            check(
                f"p90_shift_range_{sample}_{mode_name}",
                all(
                    close(a, b)
                    for a, b in zip(
                        mode_payload["p90_shift_fraction_clock_phase_range"],
                        (min(shifts), max(shifts)),
                    )
                ),
            )
    check("tsv_row_count", len(rows) == expected_rows, f"{len(rows)} vs {expected_rows}")

    failed = [item for item in checks if not item["pass"]]
    result = {
        "schema_version": 1,
        "status": "pass" if not failed else "fail",
        "checks_passed": len(checks) - len(failed),
        "checks_failed": len(failed),
        "checks": checks,
        "inputs": input_records,
        "outputs": {
            "trigger_emulation_json": record(args.json),
            "trigger_emulation_tsv": record(args.tsv),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(args.output)
    if failed:
        for item in failed:
            print(f"FAIL {item['name']}: {item['detail']}", file=sys.stderr)
        return 2
    print(f"Trigger-emulation validation passed: {len(checks)} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
