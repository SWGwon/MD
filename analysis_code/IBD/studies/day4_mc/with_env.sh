#!/usr/bin/env bash
set -euo pipefail
# Keep environment probes (including RAT version logs) under S09.
day4_result_root=/home/sgwon/MD/results/ibd/gui/S09
mkdir -p "$day4_result_root"
cd "$day4_result_root"
source /home/sgwon/MD/simulation/env.sh
export PYTHONDONTWRITEBYTECODE=1
exec "$@"
