#!/usr/bin/env bash
# Analysis of run_thickness_rescan.sh: optics grids per liner set and R
# (box_width_scan/scan_box_grid.C -> OUT/optics/grid_t{0,5,10}_r{090,092,095}.json),
# then rescan_thickness.C (-> OUT/thickness_rescan*.{png,pdf,json}).
# Usage: analyze_thickness_rescan.sh OUT_DIR
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BOX="$(cd "${HERE}/../box_width_scan" && pwd)"
OUT="$(cd "$1" && pwd)"
source "${HERE}/../../env.sh" >/dev/null 2>&1

for r in 090 092 095; do
  for set in "0 0 0" "5 20 10" "10 30 20"; do
    read -r t dw dl <<<"${set}"
    ws="$((320 - dw)),$((360 - dw)),$((400 - dw))"
    ls="$((2000 - dl)),$((2500 - dl)),$((3000 - dl))"
    rr="0.${r:1}"
    (cd "${BOX}" && root -l -b -q "scan_box_grid.C+(\"${OUT}/optics\", \"${ws}\", \"${ls}\", \"_p10_r${r}\", \
\"full fill\", \"grid_t${t}_r${r}\", \"10-inch R7081 per end (r 125 aperture)\", \
\"flat R = ${rr} on every Gd-LS border; liner set t${t}: active box = steel - ${dw} mm, length - ${dl} mm\")") \
      > "${OUT}/optics/grid_t${t}_r${r}.log" 2>&1
    echo "grid t${t} r${r}: $(grep -c '^L=' "${OUT}/optics/grid_t${t}_r${r}.log") points"
  done
done
(cd "${HERE}" && root -l -b -q "rescan_thickness.C+(\"${OUT}\")") | tee "${OUT}/thickness_rescan.log"
