#!/usr/bin/env bash
set -euo pipefail
source_precision_code=/home/sgwon/MD/analysis_code/truck2/source_precision
source_precision_output=/home/sgwon/MD/results/truck2/20261006_source_precision
source_precision_python=/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python
export OPENBLAS_NUM_THREADS=1
mkdir -p "$source_precision_output/cache" "$source_precision_output/figures"
for source_precision_stage in extract_sources autocorrelation rate_spectrum precision fit_results empirical_templates; do
    "$source_precision_python" "$source_precision_code/$source_precision_stage.py" > "$source_precision_output/$source_precision_stage.log" 2>&1
done
"$source_precision_python" "$source_precision_code/truck_waveforms.py" > "$source_precision_output/truck_waveforms.log" 2>&1
"$source_precision_python" "$source_precision_code/pulse_shapes.py" > "$source_precision_output/pulse_shapes.log" 2>&1
"$source_precision_python" "$source_precision_code/truck_waveforms.py" --all > "$source_precision_output/truck_waveforms_all.log" 2>&1
"$source_precision_python" "$source_precision_code/psd_selection.py" --train > "$source_precision_output/psd_training.log" 2>&1
"$source_precision_python" "$source_precision_code/psd_selection.py" > "$source_precision_output/psd_full.log" 2>&1
for source_precision_stage in psd_statistics verify report package; do
    "$source_precision_python" "$source_precision_code/$source_precision_stage.py" > "$source_precision_output/$source_precision_stage.log" 2>&1
done
