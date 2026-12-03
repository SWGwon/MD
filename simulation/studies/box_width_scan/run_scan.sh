#!/usr/bin/env bash
# Run 1 MeV e- (uniform) and Cs-137 (top surface) for each macro stem.
# Usage: run_scan.sh EVENTS JOBS SEED OUTPUT_DIR STEM...
#   STEM is a macro prefix written by make_macros.py, e.g. box170, box200_2L,
#   box230_L800_hs12.  Existing outputs are skipped, so an interrupted scan
#   can be resumed.  Analysis is run separately (scan_box_widths.C,
#   scan_box_grid.C).  Only the generated macros, output_common.mac and
#   ratdb/MD are hashed, so the analysis macros may be edited during a run.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIMULATION_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"

(($# >= 5)) || { sed -n '2,8p' "$0" >&2; exit 2; }
EVENTS="$1"
JOBS="$2"
SEED="$3"
OUTPUT_DIR="$4"
shift 4
mkdir -p "${OUTPUT_DIR}"

for stem in "$@"; do
  [[ -f "${SCRIPT_DIR}/macros/init_${stem}.mac" ]] \
    || { echo "missing macros for ${stem}; run make_macros.py first" >&2; exit 1; }
done

i=0
for stem in "$@"; do
  for sample in e1mev cs137_top; do
    out="${OUTPUT_DIR}/${stem}_${sample}.root"
    seed=$((SEED + 100000 * i))
    i=$((i + 1))
    [[ -f "${out}" ]] && { echo "== skip existing ${out}"; continue; }
    echo "== ${stem} ${sample}: ${EVENTS} events, seed ${seed}"
    "${SIMULATION_DIR}/run.sh" \
      --macro "${SCRIPT_DIR}/macros/${stem}_${sample}.mac" \
      --events "${EVENTS}" --jobs "${JOBS}" --seed "${seed}" \
      --output "${out}" \
      --validation outntuple \
      --input "${SCRIPT_DIR}/macros" \
      --input "${SIMULATION_DIR}/studies/cylinder_shape_comparison/output_common.mac" \
      --input "${SIMULATION_DIR}/ratdb/MD"
  done
done
echo "Results: ${OUTPUT_DIR}"
