#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_cs137_position_r_toy_smoke}"
inner_jobs="${INNER_JOBS:-8}"
mkdir -p "$work" "$work/observed" "$work/toys"

cxx="${CXX:-g++}"
read -r -a root_cflags <<<"$(root-config --cflags)"
read -r -a root_libs <<<"$(root-config --libs)"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/tests/make_synthetic_inputs.cpp" \
  -o "$work/make_inputs" "${root_libs[@]}"
"$work/make_inputs" "$work/inputs"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic -pthread \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/position_r_test_cs137.cpp" \
  -o "$work/position_r_test" "${root_libs[@]}"
"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic -pthread \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/parametric_position_r_toys.cpp" \
  -o "$work/position_r_toys" "${root_libs[@]}"

fit_common=(
  --grid "$work/inputs/grid_position_r.tsv"
  --data-minus "$work/inputs/data_m400.root"
  --data-center "$work/inputs/data_0.root"
  --data-plus "$work/inputs/data_p400.root"
  --background "$work/inputs/background.root"
  --background-alpha-scale 0.988
  --window-m400-low 71 --window-m400-high 118
  --window-center-low 35 --window-center-high 58
  --window-p400-low 91 --window-p400-high 151
)
"$work/position_r_test" "${fit_common[@]}" \
  --output "$work/observed" --jobs "$inner_jobs"

read -r h0_r h0_a h0_d observed_delta < <(
  python3 - "$work/observed/POSITION_R_TEST.json" <<'PY'
import json
from pathlib import Path
import sys
result = json.loads(Path(sys.argv[1]).read_text())
print(result["H0"]["R_m400"], result["H0"]["a"], result["H0"]["D"], result["delta_D"])
PY
)

toy_common=(
  "${fit_common[@]}"
  --nominal-common-r "$h0_r"
  --nominal-a "$h0_a"
  --observed-h0-deviance "$h0_d"
  --observed-delta "$observed_delta"
  --seed 2026082027
  --inner-jobs "$inner_jobs"
)
"$work/position_r_toys" "${toy_common[@]}" \
  --output-tsv "$work/toys/toys.tsv" \
  --state-output "$work/toys/h0_state.tsv" \
  --toy-start 0 --toys 2
"$work/position_r_toys" "${toy_common[@]}" \
  --output-tsv "$work/toys/replay.tsv" \
  --toy-start 0 --toys 1

python3 - "$work/toys/toys.tsv" "$work/toys/replay.tsv" \
  "$work/toys/h0_state.tsv" "$h0_d" <<'PY'
import csv
import math
from pathlib import Path
import sys

def rows(path):
    with Path(path).open(newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))

toys = rows(sys.argv[1])
replay = rows(sys.argv[2])
assert len(toys) == 2 and len(replay) == 1
assert all(row["status"] == "ok" for row in toys)
assert len({row["toy_seed"] for row in toys}) == 2
for row in toys:
    assert float(row["delta_D"]) >= -1e-8
    assert abs(float(row["nested_diagonal_D_match_abs"])) <= 1e-12
    assert float(row["maximum_scaled_kkt"]) < 1e-5
    assert float(row["maximum_relative_deviance_change"]) < 2e-9
    assert int(row["H0_a_upper_boundary"]) == 0
    assert int(row["H1_a_upper_boundary"]) == 0
left = {key: value for key, value in toys[0].items() if key != "wall_seconds"}
right = {key: value for key, value in replay[0].items() if key != "wall_seconds"}
assert left == right, (left, right)
state = rows(sys.argv[3])
diagnostic = {row["component"]: float(row["fitted"])
              for row in state if row["component"].startswith("h0_")}
assert math.isclose(diagnostic["h0_deviance"], float(sys.argv[4]), abs_tol=1e-8)
assert diagnostic["h0_profiler_max_scaled_kkt"] < 1e-5
print("position-R constrained toy smoke passed: 2/2 valid; toy0 replay exact")
PY
