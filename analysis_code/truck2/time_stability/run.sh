#!/usr/bin/env bash
set -euo pipefail
truck_base=/home/sgwon/MD
truck_code="$truck_base/analysis_code/truck2/time_stability"
truck_out="$truck_base/results/truck2/20261002_time_stability"
truck_python="$truck_base/analysis_code/IBD/.venv-s08/bin/python"
export PYTHONPATH="$truck_base/analysis_code/IBD/src${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS=1
mkdir -p "$truck_out"
"$truck_python" "$truck_code/prepare.py" > "$truck_out/prepare.log" 2>&1
"$truck_python" "$truck_code/extract.py" --jobs 2 > "$truck_out/extraction_scalar.log" 2>&1
"$truck_python" "$truck_code/extract.py" --waveforms --jobs 2 > "$truck_out/extraction_waveform.log" 2>&1
if [ ! -d "$truck_out/ibd_framework" ]; then
    "$truck_python" -m ibd_analysis.cli run --manifest "$truck_out/manifest.json" \
        --config "$truck_base/analysis_code/IBD/configs/day4_recorded_peak_or_exploratory.json" \
        --background "$truck_base/analysis_code/IBD/configs/day4_background.json" \
        --cache "$truck_out/framework_cache" --output "$truck_out/ibd_framework" > "$truck_out/ibd_framework.log" 2>&1
else
    "$truck_python" -m ibd_analysis.cli open "$truck_out/ibd_framework" > "$truck_out/framework_reopen.log" 2>&1
fi
for truck_stage in time_series time_statistics periodicity sensitivity source_comparison fit_components verify report; do
    "$truck_python" "$truck_code/$truck_stage.py" > "$truck_out/$truck_stage.log" 2>&1
done
printf 'Report: %s/analysis_report.html\n' "$truck_out"
