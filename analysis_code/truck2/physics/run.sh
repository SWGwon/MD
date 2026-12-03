#!/usr/bin/env bash
set -euo pipefail
truck_physics_code=/home/sgwon/MD/analysis_code/truck2/physics
truck_physics_out=/home/sgwon/MD/results/truck2/20261006_physics
truck_physics_python=/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python
export OPENBLAS_NUM_THREADS=1
mkdir -p "$truck_physics_out/per_file" "$truck_physics_out/figures"
for truck_physics_stage in analyze statistics sensitivity verify report package; do
    "$truck_physics_python" "$truck_physics_code/$truck_physics_stage.py" > "$truck_physics_out/$truck_physics_stage.log" 2>&1
done
printf 'Report: %s/PHYSICS_REPORT.html\n' "$truck_physics_out"
