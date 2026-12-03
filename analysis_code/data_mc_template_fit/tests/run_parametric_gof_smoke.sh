#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_cs137_parametric_gof_smoke}"
toys="${TOYS:-20}"
mkdir -p "$work" "$work/fit" "$work/gof"

cxx="${CXX:-g++}"
read -r -a root_cflags <<<"$(root-config --cflags)"
read -r -a root_libs <<<"$(root-config --libs)"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/tests/make_synthetic_inputs.cpp" \
  -o "$work/make_inputs" "${root_libs[@]}"
"$work/make_inputs" "$work/inputs"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/fit_cs137_template.cpp" \
  -o "$work/fit_template" "${root_libs[@]}"
"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/parametric_gof_cs137.cpp" \
  -o "$work/parametric_gof" "${root_libs[@]}"

common=(
  --grid "$work/inputs/grid.tsv"
  --data-minus "$work/inputs/data_m400.root"
  --data-center "$work/inputs/data_0.root"
  --data-plus "$work/inputs/data_p400.root"
  --background "$work/inputs/background.root"
  --direct-nodes-only
  --rmax 0.8
  --coarse-resolution-step 0.1
  --fine-resolution-step 0.01
)
"$work/fit_template" "${common[@]}" --output "$work/fit"

read -r nominal_r nominal_a observed_deviance < <(
  python3 - "$work/fit/fit_result.json" <<'PY'
import json
from pathlib import Path
import sys
best = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["best_fit"]
print(best["R_eff"], best["r_extra"], best["deviance"])
PY
)

gof_common=(
  --grid "$work/inputs/grid.tsv"
  --data-minus "$work/inputs/data_m400.root"
  --data-center "$work/inputs/data_0.root"
  --data-plus "$work/inputs/data_p400.root"
  --background "$work/inputs/background.root"
  --nominal-r "$nominal_r"
  --nominal-a "$nominal_a"
  --observed-deviance "$observed_deviance"
  --seed 123456
  --npe-per-charge 0.003047797883
  --bin-width 1
  --xmax 400
  --background-alpha-scale 1
  --rmax 0.8
  --coarse-r-step 0.005
  --coarse-resolution-step 0.1
  --fine-r-step 0.0005
  --fine-resolution-step 0.01
  --window-m400-low 61
  --window-m400-high 128
  --window-center-low 30
  --window-center-high 62
  --window-p400-low 78
  --window-p400-high 163
)
"$work/parametric_gof" "${gof_common[@]}" \
  --output-tsv "$work/gof/toys.tsv" \
  --state-output "$work/gof/h0_state.tsv" \
  --toy-start 0 --toys "$toys"
"$work/parametric_gof" "${gof_common[@]}" \
  --output-tsv "$work/gof/replay.tsv" \
  --toy-start 0 --toys 1

python3 - "$work/gof/toys.tsv" "$work/gof/replay.tsv" \
  "$observed_deviance" "$toys" <<'PY'
import csv
import math
from pathlib import Path
import sys

def rows(path):
    with Path(path).open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))

toys = rows(sys.argv[1])
replay = rows(sys.argv[2])
observed = float(sys.argv[3])
requested = int(sys.argv[4])
assert len(toys) == requested
assert all(row["status"] == "ok" for row in toys), toys
assert len({row["toy_seed"] for row in toys}) == requested
assert all(int(row["R_grid_boundary"]) == 0 for row in toys), toys
assert all(int(row["a_grid_boundary"]) == 0 for row in toys), toys
assert max(float(row["profiler_max_scaled_kkt"]) for row in toys) < 1e-5
assert max(float(row["profiler_relative_deviance_change"]) for row in toys) < 2e-9
left = {key: value for key, value in toys[0].items() if key != "wall_seconds"}
right = {key: value for key, value in replay[0].items() if key != "wall_seconds"}
assert left == right, (left, right)
exceed = sum(float(row["deviance_min"]) >= observed for row in toys)
p_value = (1 + exceed) / (requested + 1)
assert 0 < p_value <= 1
print(
    "parametric GOF smoke passed:",
    f"valid={requested}/{requested}",
    f"exceed={exceed}",
    f"p_add_one={p_value:.6g}",
)
PY
