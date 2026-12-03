#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_cs137_position_r_test_synthetic}"
jobs="${JOBS:-4}"
mkdir -p "$work" "$work/common" "$work/separate" "$work/dynamic6"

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

core_sha="$(sha256sum "$repo/analysis_code/data_mc_template_fit/fit_cs137_template.cpp" | awk '{print $1}')"
scanner_sha="$(sha256sum "$repo/analysis_code/data_mc_template_fit/position_r_test_cs137.cpp" | awk '{print $1}')"

common=(
  --grid "$work/inputs/grid_position_r.tsv"
  --background "$work/inputs/background.root"
  --jobs "$jobs"
  --background-alpha-scale 0.988
  --window-m400-low 71 --window-m400-high 118
  --window-center-low 35 --window-center-high 58
  --window-p400-low 91 --window-p400-high 151
  --core-sha256 "$core_sha"
  --scanner-sha256 "$scanner_sha"
  --wrapper-sha256 synthetic_direct_test
)

"$work/position_r_test" "${common[@]}" \
  --data-minus "$work/inputs/data_m400.root" \
  --data-center "$work/inputs/data_0.root" \
  --data-plus "$work/inputs/data_p400.root" \
  --output "$work/common"

"$work/position_r_test" "${common[@]}" \
  --data-minus "$work/inputs/data_separate_m400.root" \
  --data-center "$work/inputs/data_separate_0.root" \
  --data-plus "$work/inputs/data_separate_p400.root" \
  --output "$work/separate"

dynamic=("${common[@]}")
dynamic[1]="$work/inputs/grid.tsv"
"$work/position_r_test" "${dynamic[@]}" \
  --data-minus "$work/inputs/data_m400.root" \
  --data-center "$work/inputs/data_0.root" \
  --data-plus "$work/inputs/data_p400.root" \
  --output "$work/dynamic6"

python3 - "$work/common" "$work/separate" "$work/dynamic6" \
  "$core_sha" "$scanner_sha" <<'PY'
import csv
import json
import math
from pathlib import Path
import sys


def load(directory, expect_interpretation_allowed, node_count):
    directory = Path(directory)
    result = json.loads((directory / "POSITION_R_TEST.json").read_text())
    with (directory / "position_r_tuple_profile.tsv").open(newline="") as stream:
        tuples = list(csv.DictReader(stream, delimiter="\t"))
    with (directory / "position_r_profile.tsv").open(newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    tuple_count = node_count ** 3
    assert len(tuples) == tuple_count
    assert sum(int(row["is_diagonal"]) for row in tuples) == node_count
    assert sum(row["stage"] == "final" for row in rows) == tuple_count
    assert result["tuple_counts"] == {
        "nodes_per_position": node_count, "H0_diagonal": node_count,
        "H1_all": tuple_count, "evaluated": tuple_count,
    }
    assert result["convergence"]["all_points_passed"] is True
    assert result["convergence"]["maximum_scaled_KKT"] < 1e-5
    assert result["convergence"]["maximum_relative_deviance_change"] < 2e-9
    assert result["delta_D"] >= -1e-8
    assert result["nested_diagonal_D_match_abs"] <= (
        1e-8 * max(1.0, result["H0"]["D"])
    )
    assert result["toy_calibration"]["p_value"] is None
    assert result["toy_calibration"]["status"].startswith("allowed_not_run")
    assert result["boundary"]["toy_calibration_allowed"] is True
    assert result["boundary"]["asymptotic_interpretation_allowed"] is False
    assert result["boundary"]["interpretation_allowed"] is expect_interpretation_allowed
    assert result["code"]["core_fitter_sha256"] == sys.argv[4]
    assert result["code"]["scanner_sha256"] == sys.argv[5]
    return result


common = load(sys.argv[1], True, 5)
separate = load(sys.argv[2], False, 5)
dynamic = load(sys.argv[3], True, 6)

assert [common["H0"][key] for key in ("R_m400", "R_0", "R_p400")] == [
    0.55, 0.55, 0.55,
]
assert abs(common["H0"]["a"] - 0.45) <= 0.05
assert all(
    abs(common["H1"][key] - 0.55) <= 0.05
    for key in ("R_m400", "R_0", "R_p400")
)
assert abs(common["H1"]["a"] - 0.45) <= 0.05

assert [separate["H1"][key] for key in ("R_m400", "R_0", "R_p400")] == [
    0.50, 0.55, 0.60,
]
assert abs(separate["H1"]["a"] - 0.45) <= 0.05
assert separate["delta_D"] > 25.0
assert separate["boundary"]["H0_a_at_0_or_1"] is True
assert separate["boundary"]["H0_best_at_clipped_fine_edge"] is True

assert dynamic["H0"] == common["H0"]
assert dynamic["H1"] == common["H1"]
assert dynamic["delta_D"] == 0

print(
    "position-R synthetic gates passed:",
    f"common H0={common['H0']}, H1={common['H1']}, delta={common['delta_D']:.6g};",
    f"separate H0={separate['H0']}, H1={separate['H1']}, delta={separate['delta_D']:.6g}",
)
PY
