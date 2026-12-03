#!/usr/bin/env bash
# Box vs equal-volume cylinder: 1 MeV e- (uniform) and Cs-137 (top surface).
# Usage: run_comparison.sh [events] [jobs] [seed] [output_dir] [full|underfill2L]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIMULATION_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
PROJECT_ROOT="$(cd "${SIMULATION_DIR}/.." && pwd)"

EVENTS="${1:-30000}"
JOBS="${2:-30}"
SEED="${3:-20261109}"
FILL="${5:-full}"
case "${FILL}" in
  full) SUFFIX=""; COMPARE="compare_shapes" ;;
  underfill2L) SUFFIX="_underfill2L"; COMPARE="compare_shapes_underfill2L" ;;
  *) echo "fill must be full or underfill2L" >&2; exit 1 ;;
esac
OUTPUT_DIR="${4:-${PROJECT_ROOT}/results/simulation/cylinder_shape_comparison/$(date -u +%Y%m%dT%H%M%SZ)_${EVENTS}evt_${FILL}}"
mkdir -p "${OUTPUT_DIR}"

python3 "${SCRIPT_DIR}/make_cylinder_geo.py" > /dev/null
python3 "${SCRIPT_DIR}/make_cylinder_geo.py" --underfill-2l > /dev/null

offset=0
for sample in e1mev cs137_top; do
  for shape in box cylinder; do
    echo "== ${shape} ${sample}: ${EVENTS} events, seed $((SEED + offset))"
    "${SIMULATION_DIR}/run.sh" \
      --macro "${SCRIPT_DIR}/${shape}${SUFFIX}_${sample}.mac" \
      --events "${EVENTS}" --jobs "${JOBS}" --seed "$((SEED + offset))" \
      --output "${OUTPUT_DIR}/${shape}${SUFFIX}_${sample}.root" \
      --validation outntuple \
      --input "${SCRIPT_DIR}" --input "${SIMULATION_DIR}/ratdb/MD"
    offset=$((offset + 1000000))
  done
done

# shellcheck disable=SC1091
source "${SIMULATION_DIR}/env.sh"
root -l -b -q "${SCRIPT_DIR}/${COMPARE}.C(\"${OUTPUT_DIR}\")"
echo "Results: ${OUTPUT_DIR}"
