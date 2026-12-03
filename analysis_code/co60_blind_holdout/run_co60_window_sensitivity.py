#!/usr/bin/env python3
"""Run the predeclared center Co-60 holdout window sensitivity set."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
RUNNER = HERE / "run_co60_holdout.py"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mc-root", required=True, type=Path)
    parser.add_argument("--R-eff", required=True, type=float, dest="r_eff")
    parser.add_argument("--a-extra", required=True, type=float)
    parser.add_argument(
        "--expected-gdls-attenuation-scale", required=True, type=float
    )
    parser.add_argument(
        "--expected-pmt0-efficiency-corr", required=True, type=float
    )
    parser.add_argument(
        "--expected-pmt1-efficiency-corr", required=True, type=float
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--bootstrap-replicates-primary", type=int, default=300)
    parser.add_argument("--bootstrap-seed", type=int, default=2026082101)
    parser.add_argument("--gof-toys-primary", type=int, default=500)
    parser.add_argument("--gof-seed", type=int, default=2026082102)
    parser.add_argument("--minimum-mc-events", type=int, default=300_000)
    parser.add_argument("--cs-reference-manifest", type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--background", type=Path)
    parser.add_argument("--background-alpha-scale", type=float, default=1.0)
    parser.add_argument("--allow-unvalidated-mc", action="store_true")
    args = parser.parse_args()

    output = args.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []
    for index, preset in enumerate(("primary", "low", "high", "broad")):
        destination = output / preset
        command = [
            sys.executable, str(RUNNER),
            "--mc-root", str(args.mc_root),
            "--R-eff", str(args.r_eff),
            "--a-extra", str(args.a_extra),
            "--expected-gdls-attenuation-scale",
            str(args.expected_gdls_attenuation_scale),
            "--expected-pmt0-efficiency-corr",
            str(args.expected_pmt0_efficiency_corr),
            "--expected-pmt1-efficiency-corr",
            str(args.expected_pmt1_efficiency_corr),
            "--output-dir", str(destination),
            "--window-preset", preset,
            "--bootstrap-replicates",
            str(args.bootstrap_replicates_primary if preset == "primary" else 0),
            "--bootstrap-seed", str(args.bootstrap_seed + index),
            "--gof-toys", str(args.gof_toys_primary if preset == "primary" else 0),
            "--gof-seed", str(args.gof_seed + index),
            "--minimum-mc-events", str(args.minimum_mc_events),
            "--background-alpha-scale", str(args.background_alpha_scale),
        ]
        if args.data is not None:
            command.extend(("--data", str(args.data)))
        if args.background is not None:
            command.extend(("--background", str(args.background)))
        if args.cs_reference_manifest is not None:
            command.extend(("--cs-reference-manifest", str(args.cs_reference_manifest)))
        if args.allow_unvalidated_mc:
            command.append("--allow-unvalidated-mc")
        subprocess.run(command, check=True)
        result_path = destination / "holdout_result.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        record: dict[str, object] = {
            "preset": preset,
            "fit_window_npe": result["contract"]["fit_window_npe"],
            "primary_frozen_prediction": result["primary_frozen_prediction"],
            "diagnostic_gain_profile_not_applied":
                result["diagnostic_gain_profile_not_applied"],
            "diagnostic_two_shoulder_transfer_not_applied":
                result["diagnostic_two_shoulder_transfer_not_applied"],
            "result": str(result_path),
        }
        for key, filename in (
            ("bootstrap_summary", "bootstrap_summary.json"),
            ("parametric_gof_summary", "parametric_gof_summary.json"),
        ):
            auxiliary = destination / filename
            if auxiliary.is_file():
                record[key] = json.loads(auxiliary.read_text(encoding="utf-8"))
        records.append(record)

    payload = {
        "schema_version": 1,
        "R_eff_fixed": args.r_eff,
        "a_extra_fixed": args.a_extra,
        "gdls_attenuation_scale_fixed": args.expected_gdls_attenuation_scale,
        "pmt_efficiency_corr_id0_id1_fixed": [
            args.expected_pmt0_efficiency_corr,
            args.expected_pmt1_efficiency_corr,
        ],
        "gain_fixed": 1.0,
        "background_alpha_scale": args.background_alpha_scale,
        "primary_preset": "primary",
        "predeclared_windows_npe": {
            "primary": [65, 150],
            "low": [60, 145],
            "high": [70, 155],
            "broad": [45, 170],
        },
        "records": records,
        "interpretation": (
            "Window variation is a predeclared robustness check. Diagnostic gain is not "
            "applied to any prediction; finite-MC Pearson/JS/KS are diagnostics."
        ),
    }
    temporary = output / "WINDOW_SENSITIVITY.json.tmp"
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    temporary.replace(output / "WINDOW_SENSITIVITY.json")
    print(f"Wrote {output / 'WINDOW_SENSITIVITY.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
