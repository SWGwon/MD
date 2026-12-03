#!/usr/bin/env bash
set -euo pipefail
truck_campaign_base=/home/sgwon/MD
truck_campaign_code="$truck_campaign_base/analysis_code/truck2/campaign"
truck_campaign_out="$truck_campaign_base/results/truck2/20261006_campaign"
truck_campaign_python="$truck_campaign_base/analysis_code/IBD/.venv-s08/bin/python"
export OPENBLAS_NUM_THREADS=1
mkdir -p "$truck_campaign_out/metadata" "$truck_campaign_out/cache" "$truck_campaign_out/figures"
for truck_campaign_stage in prepare extract summarize statistics motion response_checks isolated verify report package; do
    "$truck_campaign_python" "$truck_campaign_code/$truck_campaign_stage.py" > "$truck_campaign_out/$truck_campaign_stage.log" 2>&1
done
printf 'Report: %s/analysis_report.html\n' "$truck_campaign_out"
