#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
work="${1:-/tmp/md_template_compile_concurrency}"
mkdir -p "$work"

cxx="${CXX:-g++}"
read -r -a root_cflags <<<"$(root-config --cflags)"
read -r -a root_libs <<<"$(root-config --libs)"
"$cxx" -std=c++17 -O2 -Wall -Wextra -pedantic \
  "${root_cflags[@]}" \
  "$repo/analysis_code/data_mc_template_fit/tests/make_synthetic_inputs.cpp" \
  -o "$work/make_synthetic_inputs" "${root_libs[@]}"
"$work/make_synthetic_inputs" "$work/inputs"

helper="$repo/analysis_code/data_mc_template_fit/tests/compile_and_run_concurrently.py"
runner="$repo/analysis_code/data_mc_template_fit/run_template_fit.py"
binary="$work/shared_fit_binary"
marker="$work/first.running"

PYTHONDONTWRITEBYTECODE=1 python3 "$helper" \
  --runner "$runner" --binary "$binary" --inputs "$work/inputs" \
  --output "$work/result_1" --running-marker "$marker" \
  >"$work/process_1.log" 2>&1 &
pid_1=$!

for _ in $(seq 1 600); do
  if [[ -s "$marker" ]]; then
    break
  fi
  if ! kill -0 "$pid_1" 2>/dev/null; then
    wait "$pid_1"
  fi
  sleep 0.05
done
[[ -s "$marker" ]]

PYTHONDONTWRITEBYTECODE=1 python3 "$helper" \
  --runner "$runner" --binary "$binary" --inputs "$work/inputs" \
  --output "$work/result_2" \
  >"$work/process_2.log" 2>&1 &
pid_2=$!

wait "$pid_1"
wait "$pid_2"

python3 - "$work/result_1/fit_result.json" "$work/result_2/fit_result.json" <<'PY'
import json
from pathlib import Path
import sys

left = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["best_fit"]
right = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))["best_fit"]
for key in ("R_eff", "r_extra", "deviance"):
    assert left[key] == right[key], (key, left, right)
print("two-process atomic compile/execute smoke passed", left["R_eff"], left["r_extra"])
PY
