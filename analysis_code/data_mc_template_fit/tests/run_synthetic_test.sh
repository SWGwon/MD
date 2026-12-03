#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_data_mc_template_fit_synthetic}"
mkdir -p "$work"

cxx="${CXX:-g++}"
read -r -a root_cflags <<<"$(root-config --cflags)"
read -r -a root_libs <<<"$(root-config --libs)"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/tests/make_synthetic_inputs.cpp" \
  -o "$work/make_synthetic_inputs" "${root_libs[@]}"
"$work/make_synthetic_inputs" "$work/inputs"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/fit_cs137_template.cpp" \
  -o "$work/fit_cs137_template" "${root_libs[@]}"

mkdir -p "$work/result"
"$work/fit_cs137_template" \
  --grid "$work/inputs/grid.tsv" \
  --data-minus "$work/inputs/data_m400.root" \
  --data-center "$work/inputs/data_0.root" \
  --data-plus "$work/inputs/data_p400.root" \
  --background "$work/inputs/background.root" \
  --output "$work/result" \
  --coarse-r-step 0.05 \
  --fine-r-step 0.005 \
  --coarse-resolution-step 0.10 \
  --fine-resolution-step 0.01 \
  --rmax 1.0 \
  --direct-nodes-only \
  --bootstrap-replicates 2 \
  --bootstrap-seed 740004

python3 - "$work/result/fit_result.json" "$work/result/bootstrap_summary.json" <<'PY'
import json
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["best_fit"]
bootstrap = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
assert abs(result["R_eff"] - 0.55) <= 0.015, result
assert abs(result["r_extra"] - 0.45) <= 0.05, result
assert result["deviance"] > 0
assert result["latent_profiler_converged"] is True, result
assert result["latent_profiler_max_scaled_kkt_score"] < 1e-5, result
assert result["latent_profiler_relative_deviance_change"] < 2e-9, result
assert bootstrap["r_extra_nominal_exactly_in_scan"] is True, bootstrap
assert bootstrap["r_extra_scan_center"] == result["r_extra"], (bootstrap, result)
assert bootstrap["r_extra_scan_step"] == 0.01, bootstrap
assert bootstrap["r_extra_scan_range"][0] == 0.0, bootstrap
assert bootstrap["r_extra_scan_range"][1] >= 1.0, bootstrap
assert bootstrap["R_eff_fixed_for_conditional_a_draws"] == result["R_eff"], bootstrap
assert isinstance(bootstrap["r_extra_joint_scan_boundary_fraction"], (int, float)), bootstrap
assert isinstance(
    bootstrap["r_extra_fixed_R_eff_scan_boundary_fraction"], (int, float)
), bootstrap
draws_path = Path(sys.argv[2]).with_name("bootstrap_r_extra_fixed_R_eff.txt")
draws = [float(line) for line in draws_path.read_text(encoding="utf-8").splitlines()
         if line.strip() and not line.lstrip().startswith("#")]
assert len(draws) == bootstrap["replicates"], (draws, bootstrap)
print(
    "synthetic template fit passed:",
    f"R_eff={result['R_eff']:.4f}",
    f"r_extra={result['r_extra']:.4f}",
)
PY

# Replaying the same seed at a preselected direct node must reproduce the raw
# fixed-R a draws byte for byte while avoiding the joint (R,a) scan.
mkdir -p "$work/result_fixed_r_replay"
"$work/fit_cs137_template" \
  --grid "$work/inputs/grid.tsv" \
  --data-minus "$work/inputs/data_m400.root" \
  --data-center "$work/inputs/data_0.root" \
  --data-plus "$work/inputs/data_p400.root" \
  --background "$work/inputs/background.root" \
  --output "$work/result_fixed_r_replay" \
  --coarse-r-step 0.05 \
  --fine-r-step 0.005 \
  --coarse-resolution-step 0.10 \
  --fine-resolution-step 0.01 \
  --rmax 1.0 \
  --direct-nodes-only \
  --bootstrap-replicates 2 \
  --bootstrap-seed 740004 \
  --bootstrap-fixed-r-only \
  --bootstrap-fixed-r-eff 0.55

python3 - "$work/result/bootstrap_r_extra_fixed_R_eff.txt" \
  "$work/result_fixed_r_replay/bootstrap_r_extra_fixed_R_eff.txt" \
  "$work/result_fixed_r_replay/bootstrap_summary.json" <<'PY'
import json
from pathlib import Path
import sys

full = Path(sys.argv[1]).read_bytes()
replay = Path(sys.argv[2]).read_bytes()
summary = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
assert replay == full, (full, replay)
assert summary["bootstrap_mode"] == "fixed-R replay only", summary
assert summary["joint_R_eff_and_r_extra_fields_present"] is False, summary
assert summary["R_eff_fixed_for_conditional_a_draws"] == 0.55, summary
assert summary["r_extra_scan_center"] >= 0.0, summary
assert summary["r_extra_joint_scan_boundary_fraction"] is None, summary
assert isinstance(
    summary["r_extra_fixed_R_eff_scan_boundary_fraction"], (int, float)
), summary
print("fixed-R bootstrap replay passed: raw a draws are byte-identical")
PY

for bin_width in 0.5 1 2; do
  label="${bin_width/./p}"
  mkdir -p "$work/result_binwidth_$label"
  "$work/fit_cs137_template" \
    --grid "$work/inputs/grid.tsv" \
    --data-minus "$work/inputs/data_m400.root" \
    --data-center "$work/inputs/data_0.root" \
    --data-plus "$work/inputs/data_p400.root" \
    --background "$work/inputs/background.root" \
    --output "$work/result_binwidth_$label" \
    --bin-width "$bin_width" \
    --direct-nodes-only \
    --rmax 0.8 \
    --coarse-resolution-step 0.10 \
    --fine-resolution-step 0.01
done

python3 - \
  "$work/result_binwidth_0p5/fit_result.json" \
  "$work/result_binwidth_1/fit_result.json" \
  "$work/result_binwidth_2/fit_result.json" <<'PY'
import json
from pathlib import Path
import sys

fits = [json.loads(Path(path).read_text(encoding="utf-8"))["best_fit"] for path in sys.argv[1:]]
r_values = [float(fit["R_eff"]) for fit in fits]
a_values = [float(fit["r_extra"]) for fit in fits]
assert all(abs(value - 0.55) <= 0.015 for value in r_values), fits
assert all(abs(value - 0.45) <= 0.08 for value in a_values), fits
assert max(r_values) - min(r_values) <= 0.01, fits
assert max(a_values) - min(a_values) <= 0.02, fits
print("bin-width invariance passed:", list(zip((0.5, 1.0, 2.0), r_values, a_values)))
PY

# A completely independent MC seed grid must give the same selected R node and
# a statistically compatible stochastic-width estimate against the same data.
mkdir -p "$work/result_seed2"
"$work/fit_cs137_template" \
  --grid "$work/inputs/grid_seed2.tsv" \
  --data-minus "$work/inputs/data_m400.root" \
  --data-center "$work/inputs/data_0.root" \
  --data-plus "$work/inputs/data_p400.root" \
  --background "$work/inputs/background.root" \
  --output "$work/result_seed2" \
  --direct-nodes-only \
  --rmax 0.8 \
  --coarse-resolution-step 0.10 \
  --fine-resolution-step 0.01

python3 - "$work/result/fit_result.json" "$work/result_seed2/fit_result.json" <<'PY'
import json
from pathlib import Path
import sys

first, second = [
    json.loads(Path(path).read_text(encoding="utf-8"))["best_fit"]
    for path in sys.argv[1:]
]
assert first["R_eff"] == second["R_eff"] == 0.55, (first, second)
assert abs(first["r_extra"] - second["r_extra"]) <= 0.04, (first, second)
assert abs(second["r_extra"] - 0.45) <= 0.05, second
assert second["latent_profiler_converged"] is True, second
assert second["latent_profiler_max_scaled_kkt_score"] < 1e-5, second
print("independent-MC-seed closure passed:", first["r_extra"], second["r_extra"])
PY
