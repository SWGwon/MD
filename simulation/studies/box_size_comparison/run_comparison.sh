#!/usr/bin/env bash
# Baseline 170 x 170 box vs 300 x 300 box: 1 MeV e- (uniform) and Cs-137 (top surface).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIMULATION_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
PROJECT_ROOT="$(cd "${SIMULATION_DIR}/.." && pwd)"
SHAPE_DIR="${SIMULATION_DIR}/studies/cylinder_shape_comparison"

EVENTS="${1:-30000}"
JOBS="${2:-30}"
SEED="${3:-20261111}"
OUTPUT_DIR="${4:-${PROJECT_ROOT}/results/simulation/box_size_comparison/$(date -u +%Y%m%dT%H%M%SZ)_${EVENTS}evt}"
mkdir -p "${OUTPUT_DIR}"

offset=0
for sample in e1mev cs137_top; do
  for geometry in box box300; do
    macro_dir="${SCRIPT_DIR}"
    [[ "${geometry}" == box ]] && macro_dir="${SHAPE_DIR}"
    echo "== ${geometry} ${sample}: ${EVENTS} events, seed $((SEED + offset))"
    "${SIMULATION_DIR}/run.sh" \
      --macro "${macro_dir}/${geometry}_${sample}.mac" \
      --events "${EVENTS}" --jobs "${JOBS}" --seed "$((SEED + offset))" \
      --output "${OUTPUT_DIR}/${geometry}_${sample}.root" \
      --validation outntuple \
      --input "${SCRIPT_DIR}" --input "${SHAPE_DIR}" --input "${SIMULATION_DIR}/ratdb/MD"
    offset=$((offset + 1000000))
  done
done

# shellcheck disable=SC1091
source "${SIMULATION_DIR}/env.sh"
root -l -b -q "${SCRIPT_DIR}/compare_box_sizes.C(\"${OUTPUT_DIR}\")"
echo "Results: ${OUTPUT_DIR}"
