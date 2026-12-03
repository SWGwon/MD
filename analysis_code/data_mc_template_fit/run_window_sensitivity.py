#!/usr/bin/env python3
"""Run the predeclared edge-window envelope without empirical re-fitting."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
RUNNER = HERE / "run_template_fit.py"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-manifest", type=Path, action="append", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--bootstrap-replicates-primary", type=int, default=0)
    parser.add_argument("--background-alpha-scale", type=float, default=1.0)
    args = parser.parse_args()
    output = args.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, object]] = []
    for preset in ("w0", "w1", "w2", "w3", "w4", "broad"):
        destination = output / preset.replace("-", "_")
        command = [sys.executable, str(RUNNER)]
        for manifest in args.run_manifest:
            command.extend(["--run-manifest", str(manifest)])
        command.extend([
            "--output-dir", str(destination),
            "--window-preset", preset,
            "--bootstrap-replicates",
            str(args.bootstrap_replicates_primary if preset == "w0" else 0),
            "--background-alpha-scale", str(args.background_alpha_scale),
        ])
        subprocess.run(command, check=True)
        fit = json.loads((destination / "fit_result.json").read_text(encoding="utf-8"))
        records.append({
            "preset": preset,
            "fit_windows": fit["fit_contract"]["fixed_fit_windows_npe_by_position"],
            "R_eff": fit["best_fit"]["R_eff"],
            "r_extra": fit["best_fit"]["r_extra"],
            "joint_poisson_deviance_over_ndf":
                fit["best_fit"]["deviance_over_ndf"],
            "finite_mc_pearson_chi2_over_ndf_diagnostic":
                fit["best_fit"]["finite_mc_pearson_chi2_over_ndf"],
            "result": str(destination / "fit_result.json"),
        })

    r_values = [float(record["R_eff"]) for record in records[:5]]
    a_values = [float(record["r_extra"]) for record in records[:5]]
    payload = {
        "schema_version": 2,
        "primary_preset": "w0",
        "edge_window_envelope_presets": ["w0", "w1", "w2", "w3", "w4"],
        "broad_role": "global-model validation only",
        "background_alpha_scale": args.background_alpha_scale,
        "records": records,
        "edge_window_systematic_envelope": {
            "R_eff_min_max": [min(r_values), max(r_values)],
            "r_extra_min_max": [min(a_values), max(a_values)],
        },
        "caution": (
            "The envelope is a model/window sensitivity, not a statistical interval. "
            "The finite-MC Pearson value is diagnostic and has no calibrated p-value."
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
