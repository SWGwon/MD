#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_cs137_joint_attenuation_position_r_synthetic}"
mkdir -p "$work" "$work/inputs" "$work/grids" "$work/jobs1" "$work/jobs4"

cxx="${CXX:-g++}"
read -r -a root_cflags <<<"$(root-config --cflags)"
read -r -a root_libs <<<"$(root-config --libs)"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/tests/make_synthetic_inputs.cpp" \
  -o "$work/make_inputs" "${root_libs[@]}"
"$work/make_inputs" "$work/inputs"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "$repo/analysis_code/data_mc_template_fit/tests/make_joint_attenuation_synthetic_grids.cpp" \
  -o "$work/make_scale_grids"
"$work/make_scale_grids" "$work/inputs" "$work/grids"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic -pthread \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/attenuation_position_r_test_cs137.cpp" \
  -o "$work/joint_scanner" "${root_libs[@]}"

core_sha="$(sha256sum "$repo/analysis_code/data_mc_template_fit/fit_cs137_template.cpp" | awk '{print $1}')"
position_sha="$(sha256sum "$repo/analysis_code/data_mc_template_fit/position_r_test_cs137.cpp" | awk '{print $1}')"
attenuation_sha="$(sha256sum "$repo/analysis_code/data_mc_template_fit/attenuation_position_r_test_cs137.cpp" | awk '{print $1}')"

common=(
  --scale-grid "0.25=$work/grids/grid_scale_0p25.tsv"
  --scale-grid "0.5=$work/grids/grid_scale_0p5.tsv"
  --scale-grid "1=$work/grids/grid_scale_1.tsv"
  --scale-grid "2=$work/grids/grid_scale_2.tsv"
  --scale-grid "4=$work/grids/grid_scale_4.tsv"
  --data-minus "$work/inputs/data_m400.root"
  --data-center "$work/inputs/data_0.root"
  --data-plus "$work/inputs/data_p400.root"
  --background "$work/inputs/background.root"
  --background-alpha-scale 0.988
  --window-m400-low 71 --window-m400-high 118
  --window-center-low 35 --window-center-high 58
  --window-p400-low 91 --window-p400-high 151
  --core-sha256 "$core_sha"
  --position-r-scanner-sha256 "$position_sha"
  --attenuation-scanner-sha256 "$attenuation_sha"
  --wrapper-sha256 synthetic_direct_test
)

"$work/joint_scanner" "${common[@]}" --jobs 1 --output "$work/jobs1"
"$work/joint_scanner" "${common[@]}" --jobs 4 --output "$work/jobs4"

cmp "$work/jobs1/attenuation_position_r_profile.tsv" \
    "$work/jobs4/attenuation_position_r_profile.tsv"
cmp "$work/jobs1/attenuation_position_r_tuple_profile.tsv" \
    "$work/jobs4/attenuation_position_r_tuple_profile.tsv"

python3 - "$work/jobs1" "$work/jobs4" \
  "$core_sha" "$position_sha" "$attenuation_sha" <<'PY'
import csv
import json
import math
from pathlib import Path
import sys


def load(path):
    path = Path(path)
    result = json.loads((path / "ATTENUATION_POSITION_R_TEST.json").read_text())
    with (path / "attenuation_position_r_tuple_profile.tsv").open(newline="") as stream:
        tuples = list(csv.DictReader(stream, delimiter="\t"))
    with (path / "attenuation_position_r_profile.tsv").open(newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(tuples) == 5 * 3 ** 3
    assert sum(int(row["is_diagonal"]) for row in tuples) == 5 * 3
    assert sum(row["stage"] == "final" for row in rows) == 5 * 3 ** 3
    assert result["tuple_counts"] == {
        "attenuation_scales": 5,
        "H0_diagonal_total": 15,
        "H1_all_total": 135,
        "evaluated": 135,
    }
    assert result["convergence"]["all_points_passed"] is True
    assert result["convergence"]["maximum_scaled_KKT"] < 1e-5
    assert result["convergence"]["maximum_relative_deviance_change"] < 2e-9
    assert result["delta_D"] >= -1e-8
    assert result["nested_diagonal_D_match_abs"] <= (
        1e-8 * max(1.0, result["H0"]["position_R"]["D"])
    )
    assert result["code"]["core_fitter_sha256"] == sys.argv[3]
    assert result["code"]["position_r_scanner_sha256"] == sys.argv[4]
    assert result["code"]["attenuation_scanner_sha256"] == sys.argv[5]
    assert result["toy_calibration"]["p_value"] is None
    assert result["boundary"]["toy_calibration_allowed"] is False
    assert result["boundary"]["coarse_audit_only"] is True
    assert result["boundary"][
        "boundary_eligible_for_future_full_refit_toys"
    ] is False
    assert result["boundary"]["continuous_L_and_R_interpretation_allowed"] is False
    assert result["boundary"][
        "finite_grid_minima_bracketed_away_from_declared_endpoints"
    ] is False
    assert result["boundary"]["all_per_scale_conditional_R_minima_interior"] is True
    assert result["boundary"]["any_conditional_H0_R_at_grid_boundary"] is False
    assert result["boundary"]["any_conditional_H1_R_at_grid_boundary"] is False
    assert result["boundary"][
        "no_per_scale_conditional_artificial_a_upper_boundary"
    ] is False
    assert result["boundary"][
        "any_conditional_H0_artificial_upper_a_boundary"
    ] is True
    assert result["boundary"][
        "any_conditional_H1_artificial_upper_a_boundary"
    ] is True
    assert len(result["per_scale_conditional_minima"]) == 5
    for conditional in result["per_scale_conditional_minima"]:
        assert set(conditional["boundary"]) == {
            "H0_R_at_grid_boundary", "H1_any_R_at_grid_boundary",
            "H0_physical_lower_a_boundary", "H1_physical_lower_a_boundary",
            "H0_artificial_upper_a_boundary", "H1_artificial_upper_a_boundary",
            "H0_best_at_clipped_fine_edge", "H1_best_at_clipped_fine_edge",
        }
    return result


jobs1 = load(sys.argv[1])
jobs4 = load(sys.argv[2])
for hypothesis in ("H0", "H1"):
    winner = jobs1[hypothesis]
    assert winner["gdls_attenuation_scale"] == 1.0
    position = winner["position_R"]
    assert [position[key] for key in ("R_m400", "R_0", "R_p400")] == [
        0.55, 0.55, 0.55,
    ]
    assert abs(position["a"] - 0.45) <= 0.05
assert jobs1["delta_D"] == 0.0

# Parallel scheduling must not affect any scientific field.  Runtime is the
# sole expected JSON difference.
jobs1.pop("runtime")
jobs4.pop("runtime")
assert jobs1 == jobs4

print(
    "joint attenuation/position-R synthetic gates passed:",
    f"H0={jobs1['H0']}, H1={jobs1['H1']}, delta={jobs1['delta_D']:.6g}",
)
PY
