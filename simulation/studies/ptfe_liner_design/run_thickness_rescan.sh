#!/usr/bin/env bash
# PTFE liner thickness rescan of the 10" 4 x 4 module (HANDOFF item: cell-size
# rescan with the liner taken out of the Gd-LS volume).
# Usage: run_thickness_rescan.sh OUT_DIR [EVENTS=10000] [JOBS=30]
#
# Steel inner size S x S x L, S in {320, 360, 400}, L in {2000, 2500, 3000}.
# Liner variants (make_array.py --liner-ptfe T --liner-back B):
#   ref        no liner (Gd-LS fills the steel; coating-like reference)
#   ptfe5      5 mm plates, 4.75 mm dead Gd-LS behind (design A: gap + post skin)
#   ptfe10     10 mm plates, 4.75 mm dead Gd-LS behind (design A as modelled)
#   ptfe5_b0   5 mm plates directly on the steel
#   ptfe10_b0  10 mm plates directly on the steel
# IBD (optics off, truth): ibd_module_size/run_study.sh -> OUT_DIR/ibd
# Optics (1 MeV e-, Cs-137): box_width_scan/run_scan.sh, 10" end caps, flat
#   reflectivity R in {0.90, 0.92, 0.95} on every Gd-LS border, for the active
#   Gd-LS box of each liner set (rounded to whole mm):
#     t0  W = S,      L
#     t5  W = S - 20, L - 10     (ptfe5;  also ptfe10_b0: W = S - 20, L - 20)
#     t10 W = S - 30, L - 20     (ptfe10)
#   ptfe5_b0 (W = S - 10) is interpolated between t0 and t5 in the analysis.
#   -> OUT_DIR/optics
# Existing outputs are skipped (both runners), so the scan can be resumed.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STUDIES="$(cd "${HERE}/.." && pwd)"
IBD="${STUDIES}/ibd_module_size"
BOX="${STUDIES}/box_width_scan"

(($# >= 1)) || { sed -n '2,24p' "$0" >&2; exit 2; }
OUT="$1"
EVENTS="${2:-10000}"
JOBS="${3:-30}"
mkdir -p "${OUT}/ibd" "${OUT}/optics"

SS=(320 360 400)
LS=(2000 2500 3000)
RS=(0.90 0.92 0.95)

# ---- IBD arrays -------------------------------------------------------------
# Envelopes 4 S + 12 for the new lengths (truth only, 5" default end caps).
python3 "${BOX}/make_macros.py" --widths 1292 1452 1612 --lengths "${LS[@]}" --fill full >/dev/null
stems=()
for s in "${SS[@]}"; do
  for l in "${LS[@]}"; do
    python3 "${IBD}/make_array.py" --n 4 --width "${s}" --length "${l}" >/dev/null
    stems+=("array4x4_${s}_L${l}")
    for t in 5 10; do
      for b in 4.75 0; do
        stems+=("$(python3 "${IBD}/make_array.py" --n 4 --width "${s}" --length "${l}" \
          --liner-ptfe "${t}" --liner-back "${b}" | cut -d' ' -f1)")
      done
    done
  done
done
"${IBD}/run_study.sh" "${EVENTS}" "${JOBS}" 20261117 "${OUT}/ibd" "${stems[@]}"

# ---- Optics -----------------------------------------------------------------
ostems=()
for r in "${RS[@]}"; do
  tag="r$(python3 -c "print(round(100 * ${r}))" | xargs printf '%03d')"
  for set in "0 0" "20 10" "30 20"; do
    read -r dw dl <<<"${set}"
    ws=() ls=()
    for s in "${SS[@]}"; do ws+=($((s - dw))); done
    for l in "${LS[@]}"; do ls+=($((l - dl))); done
    python3 "${BOX}/make_macros.py" --widths "${ws[@]}" --lengths "${ls[@]}" --fill full --pmt 10 \
      --reflectivity "${r}" >/dev/null
    for l in "${ls[@]}"; do
      for w in "${ws[@]}"; do ostems+=("box${w}_L${l}_p10_${tag}"); done
    done
  done
done
# Reuse the 2026-11-12 R = 0.95 runs that coincide with t0 at L = 2000.
prev=/home/sgwon/MD/results/simulation/box_width_scan/20261112_10000evt_grid_p10_full_r095
for w in "${SS[@]}"; do
  for smp in e1mev cs137_top; do
    f="${prev}/box${w}_L2000_p10_r095_${smp}.root"
    [[ -f "${f}" && ! -e "${OUT}/optics/$(basename "${f}")" ]] && ln -s "${f}" "${OUT}/optics/"
  done
done
"${BOX}/run_scan.sh" "${EVENTS}" "${JOBS}" 20261118 "${OUT}/optics" "${ostems[@]}"
echo "thickness rescan done: ${OUT}"
