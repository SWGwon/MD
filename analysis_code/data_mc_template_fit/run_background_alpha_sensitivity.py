#!/usr/bin/env python3
"""Run the predeclared high-energy-sideband background-alpha sensitivity."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
RUNNER = HERE / "run_template_fit.py"
SCALES = (
    ("ttt_nominal", 1.0),
    ("sideband_central", 0.988),
    ("sideband_minus_1p2pct", 0.988 * 0.988),
    ("sideband_plus_1p2pct", 0.988 * 1.012),
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-manifest", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--window-preset", default="w0")
    args = parser.parse_args()
    output = args.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, object]] = []
    for label, scale in SCALES:
        destination = output / label
        command = [sys.executable, str(RUNNER)]
        for manifest in args.run_manifest:
            command.extend(("--run-manifest", str(manifest)))
        command.extend((
            "--output-dir", str(destination),
            "--window-preset", args.window_preset,
            "--background-alpha-scale", str(scale),
            "--bootstrap-replicates", "0",
        ))
        subprocess.run(command, check=True)
        fit_path = destination / "fit_result.json"
        fit = json.loads(fit_path.read_text(encoding="utf-8"))
        records.append({
            "label": label,
            "background_alpha_scale": scale,
            "R_eff": fit["best_fit"]["R_eff"],
            "r_extra": fit["best_fit"]["r_extra"],
            "deviance": fit["best_fit"]["deviance"],
            "result": str(fit_path),
        })

    nominal = records[0]
    sideband = records[1:]
    payload = {
        "schema_version": 1,
        "window_preset": args.window_preset,
        "scale_definition": "alpha=(T_source/T_off)*background_alpha_scale",
        "sideband_measurement": {
            "central": 0.988,
            "relative_variation": 0.012,
            "low_high": [0.988 * 0.988, 0.988 * 1.012],
            "control_region_npe": [400, 2000],
            "excluded_region_reason": "160--300 NPE can contain source tail",
        },
        "records": records,
        "sideband_systematic_envelope": {
            "R_eff_min_max": [
                min(float(row["R_eff"]) for row in sideband),
                max(float(row["R_eff"]) for row in sideband),
            ],
            "r_extra_min_max": [
                min(float(row["r_extra"]) for row in sideband),
                max(float(row["r_extra"]) for row in sideband),
            ],
            "max_abs_R_eff_shift_from_ttt_nominal": max(
                abs(float(row["R_eff"]) - float(nominal["R_eff"])) for row in sideband
            ),
            "max_abs_r_extra_shift_from_ttt_nominal": max(
                abs(float(row["r_extra"]) - float(nominal["r_extra"])) for row in sideband
            ),
        },
        "interpretation": (
            "This is a fixed background-normalization systematic. It is not a new "
            "background nuisance and the sideband does not select the fit window."
        ),
    }
    temporary = output / "BACKGROUND_ALPHA_SENSITIVITY.json.tmp"
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    temporary.replace(output / "BACKGROUND_ALPHA_SENSITIVITY.json")
    print(f"Wrote {output / 'BACKGROUND_ALPHA_SENSITIVITY.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
