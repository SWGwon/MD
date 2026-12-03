#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_co60_blind_holdout_synthetic}"
mkdir -p "$work"

cxx="${CXX:-g++}"
read -r -a root_cflags <<<"$(root-config --cflags)"
read -r -a root_libs <<<"$(root-config --libs)"

"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/co60_blind_holdout/tests/make_synthetic_inputs.cpp" \
  -o "$work/make_synthetic_inputs" "${root_libs[@]}"
"$work/make_synthetic_inputs" "$work/inputs"

python3 "$repo/analysis_code/co60_blind_holdout/tests/test_validate_mc_fixture.py" \
  "$repo/analysis_code/co60_blind_holdout/run_co60_holdout.py"

python3 - "$repo/analysis_code/co60_blind_holdout/run_co60_holdout.py" <<'PY'
import importlib.util
from pathlib import Path
import sys

spec = importlib.util.spec_from_file_location("co60_holdout_wrapper", sys.argv[1])
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)
common = {"path": "/repo/simulation/ratdb/MD/OPTICS.ratdb", "sha256": "base"}
left = {"inputs": {"declared": [
    common,
    {"path": "/repo/simulation/studies/grid_A/node/GdLS_RENE_override.ratdb",
     "sha256": "override"},
]}}
right = {"inputs": {"declared": [
    common,
    {"path": "/repo/simulation/studies/grid_B/node/GdLS_RENE_override.ratdb",
     "sha256": "override"},
]}}
assert module.ratdb_asset_hashes(left, Path("left")) == module.ratdb_asset_hashes(
    right, Path("right")
)
assert module.manifest_worker_seeds(
    {"workers": [{"seed": 1190000001}, {"seed": 1190000002}]}, Path("co")
) == {1190000001, 1190000002}
try:
    module.manifest_worker_seeds(
        {"workers": [{"seed": 1}, {"seed": 1}]}, Path("duplicate")
    )
except ValueError:
    pass
else:
    raise AssertionError("duplicate worker seeds were not rejected")
print("path-independent full-record RATDB role regression passed")
PY

python3 "$repo/analysis_code/co60_blind_holdout/run_co60_holdout.py" \
  --mc-root "$work/inputs/Co60.root" \
  --data "$work/inputs/Co60_data.root" \
  --background "$work/inputs/background.root" \
  --R-eff 0.55 \
  --a-extra 0.50 \
  --expected-gdls-attenuation-scale 2 \
  --expected-pmt0-efficiency-corr 1.1545479515879176 \
  --expected-pmt1-efficiency-corr 0.8661398590025138 \
  --window-preset primary \
  --bootstrap-replicates 12 \
  --bootstrap-seed 980004 \
  --gof-toys 20 \
  --gof-seed 980005 \
  --allow-unvalidated-mc \
  --output-dir "$work/result"

python3 - "$work/result" <<'PY'
import json
from pathlib import Path
import sys

result_dir = Path(sys.argv[1])
result = json.loads((result_dir / "holdout_result.json").read_text(encoding="utf-8"))
primary = result["primary_frozen_prediction"]
gain = result["diagnostic_gain_profile_not_applied"]
shoulders = result["diagnostic_two_shoulder_transfer_not_applied"]
provenance = json.loads((result_dir / "PROVENANCE.json").read_text(encoding="utf-8"))
blind = provenance["blind_contract"]
assert result["contract"]["fit_window_npe"] == [65, 150], result
assert result["contract"]["gain_fixed_primary"] == 1.0, result
assert gain["applied_to_primary_prediction"] is False, gain
assert abs(gain["best_gain"] - 1.0) <= 0.035, gain
assert primary["jensen_shannon_nats"] < 0.006, primary
assert primary["maximum_cdf_distance"] < 0.035, primary
assert primary["source_area_nuisance"] > 10000, primary
assert 100.0 < shoulders["split_npe"] < 109.0, shoulders
assert shoulders["applied_to_primary_prediction"] is False, shoulders
assert shoulders["consistency_gate_pass"] is True, shoulders
assert abs(shoulders["gain_low"] - 1.0) <= 0.035, shoulders
assert abs(shoulders["gain_high"] - 1.0) <= 0.035, shoulders
assert blind["gdls_attenuation_scale_fixed"] == 2.0, blind
assert blind["pmt_efficiency_corr_id0_id1_fixed"] == [
    1.1545479515879176, 0.8661398590025138
], blind
assert blind["pmt_efficiency_corr_geometric_mean"] == 1.0, blind
assert blind["gdls_force_full_record_override_expected"] is False, blind
for name in (
    "bootstrap.tsv", "bootstrap_summary.json", "co60_holdout_overlay.png",
    "diagnostic_gain_profile.tsv", "diagnostics.root", "PROVENANCE.json", "pulls.tsv",
    "parametric_gof_toys.tsv", "parametric_gof_summary.json",
):
    assert (result_dir / name).is_file(), name
bootstrap = json.loads((result_dir / "bootstrap_summary.json").read_text(encoding="utf-8"))
assert bootstrap["replicates"] == 12, bootstrap
gof = json.loads((result_dir / "parametric_gof_summary.json").read_text(encoding="utf-8"))
assert gof["toys"] == 20, gof
assert all(0 < value <= 1 for value in gof["empirical_upper_tail_p"].values()), gof
print(
    "synthetic Co-60 holdout passed:",
    f"g_diag={gain['best_gain']:.4f}",
    f"JS={primary['jensen_shannon_nats']:.5g}",
    f"KS={primary['maximum_cdf_distance']:.5g}",
)
PY

python3 "$repo/analysis_code/co60_blind_holdout/run_co60_window_sensitivity.py" \
  --mc-root "$work/inputs/Co60.root" \
  --data "$work/inputs/Co60_data.root" \
  --background "$work/inputs/background.root" \
  --R-eff 0.55 \
  --a-extra 0.50 \
  --expected-gdls-attenuation-scale 2 \
  --expected-pmt0-efficiency-corr 1.1545479515879176 \
  --expected-pmt1-efficiency-corr 0.8661398590025138 \
  --bootstrap-replicates-primary 0 \
  --gof-toys-primary 0 \
  --allow-unvalidated-mc \
  --output-dir "$work/window_result"

python3 - "$work/window_result/WINDOW_SENSITIVITY.json" <<'PY'
import json
from pathlib import Path
import sys

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert payload["gdls_attenuation_scale_fixed"] == 2.0, payload
assert payload["pmt_efficiency_corr_id0_id1_fixed"] == [
    1.1545479515879176, 0.8661398590025138
], payload
assert [row["preset"] for row in payload["records"]] == [
    "primary", "low", "high", "broad"
], payload
for row in payload["records"]:
    shoulders = row["diagnostic_two_shoulder_transfer_not_applied"]
    assert shoulders["consistency_gate_pass"] is True, (row["preset"], shoulders)
    assert shoulders["applied_to_primary_prediction"] is False, shoulders
print("window-wrapper optical-contract/shoulder regression passed")
PY

python3 "$repo/analysis_code/co60_blind_holdout/run_co60_holdout.py" \
  --mc-root "$work/inputs/Co60.root" \
  --data "$work/inputs/Co60_data_distorted.root" \
  --background "$work/inputs/background.root" \
  --R-eff 0.55 \
  --a-extra 0.50 \
  --expected-gdls-attenuation-scale 2 \
  --expected-pmt0-efficiency-corr 1.1545479515879176 \
  --expected-pmt1-efficiency-corr 0.8661398590025138 \
  --window-preset primary \
  --allow-unvalidated-mc \
  --output-dir "$work/result_distorted"

python3 - "$work/result_distorted/holdout_result.json" <<'PY'
import json
from pathlib import Path
import sys

result = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
shoulders = result["diagnostic_two_shoulder_transfer_not_applied"]
assert shoulders["consistency_gate_pass"] is False, shoulders
assert shoulders["absolute_gain_difference"] > 0.03, shoulders
assert shoulders["applied_to_primary_prediction"] is False, shoulders
print(
    "distorted shoulder-gate regression passed:",
    f"g_low={shoulders['gain_low']:.4f}",
    f"g_high={shoulders['gain_high']:.4f}",
)
PY
