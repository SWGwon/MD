#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_ROOT="${1:-/home/sgwon/MD/data/final_module}"
OUT_DIR="${2:-$SCRIPT_DIR/../../results/compton_edge/final_module_no_vs_gel_$(date +%Y%m%d_%H%M%S)}"

die() {
    echo "Error: $*" >&2
    exit 1
}

for condition in no_coupling optical_gel; do
    for name in background Co60 Cs137; do
        [[ -f "$DATA_ROOT/$condition/${name}_1hr_prod.root" ]] || \
            die "Missing input: $DATA_ROOT/$condition/${name}_1hr_prod.root"
    done
done

if [[ -d "$OUT_DIR" ]] && [[ -n "$(find "$OUT_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    die "Output directory is not empty: $OUT_DIR"
fi
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"

analyze() {
    local condition="$1"
    local source="$2"
    local suffix="$3"
    local xmax="$4"
    local bins="$5"
    local data="$DATA_ROOT/$condition"
    "$SCRIPT_DIR/run_compton_edge_analysis.sh" \
        -s "$data/${source}_1hr_prod.root" \
        -b "$data/background_1hr_prod.root" \
        -O "$OUT_DIR" \
        -o "${source}_${condition}_${suffix}" \
        -L "${source} (${condition})" \
        -g 1.0e7 -B -1 -q 1.0 -n "$bins" -x 0 -X "$xmax" \
        -C 0,1 -c 125.0e6 \
        >"$OUT_DIR/${source}_${condition}_${suffix}.log" 2>&1
}

for condition in no_coupling optical_gel; do
    analyze "$condition" Co60 broad 1500 750
    analyze "$condition" Cs137 broad 800 800
    analyze "$condition" Co60 zoom 220 110
    analyze "$condition" Cs137 zoom 100 100
done

fit_edge() {
    local condition="$1"
    local source="$2"
    local xmin="$3"
    local xmax="$4"
    local tag="$5"
    "$SCRIPT_DIR/run_compton_edge_fit.sh" \
        -i "$OUT_DIR/${source}_${condition}_zoom_histograms.root" \
        -x "$xmin" -X "$xmax" \
        -o "$OUT_DIR/${source}_${condition}_edge${tag}" \
        -H hTotalSub -M erfc_linear \
        >"$OUT_DIR/${source}_${condition}_edge${tag}.log" 2>&1
}

for condition in no_coupling optical_gel; do
    fit_edge "$condition" Co60 65 140 ""
    fit_edge "$condition" Cs137 34 70 ""
    fit_edge "$condition" Co60 65 132.5 "_xmax_132p5"
    fit_edge "$condition" Co60 65 140 "_xmax_140"
    fit_edge "$condition" Co60 65 147.5 "_xmax_147p5"
    fit_edge "$condition" Cs137 34 66.4 "_xmax_66p4"
    fit_edge "$condition" Cs137 34 70 "_xmax_70"
    fit_edge "$condition" Cs137 34 73.6 "_xmax_73p6"
done

root -l -b -q \
    "$SCRIPT_DIR/summarize_final_module_no_vs_pad.C+(\"$OUT_DIR/Co60_no_coupling_broad_histograms.root\",\"$OUT_DIR/Co60_optical_gel_broad_histograms.root\",\"$OUT_DIR/Cs137_no_coupling_broad_histograms.root\",\"$OUT_DIR/Cs137_optical_gel_broad_histograms.root\",\"$OUT_DIR/final_module_no_vs_gel_metrics.txt\",\"optical_gel\")" \
    >"$OUT_DIR/metrics.log" 2>&1

edge_value() {
    awk '$1 == "edge" {print $2; exit}' "$1"
}

co_no_edge="$(edge_value "$OUT_DIR/Co60_no_coupling_edge_compton_edge_fit.txt")"
co_gel_edge="$(edge_value "$OUT_DIR/Co60_optical_gel_edge_compton_edge_fit.txt")"
cs_no_edge="$(edge_value "$OUT_DIR/Cs137_no_coupling_edge_compton_edge_fit.txt")"
cs_gel_edge="$(edge_value "$OUT_DIR/Cs137_optical_gel_edge_compton_edge_fit.txt")"

root -l -b -q \
    "$SCRIPT_DIR/plot_final_module_no_vs_pad_overlay.C+(\"$OUT_DIR/Co60_no_coupling_zoom_histograms.root\",\"$OUT_DIR/Co60_optical_gel_zoom_histograms.root\",\"Co-60: total spectrum\",20,165,$co_no_edge,$co_gel_edge,\"$OUT_DIR/Co60_no_vs_gel_overlay.png\",\"Optical gel\",\"#078A7A\")" \
    >"$OUT_DIR/Co60_overlay.log" 2>&1
root -l -b -q \
    "$SCRIPT_DIR/plot_final_module_no_vs_pad_overlay.C+(\"$OUT_DIR/Cs137_no_coupling_zoom_histograms.root\",\"$OUT_DIR/Cs137_optical_gel_zoom_histograms.root\",\"Cs-137: total spectrum\",10,75,$cs_no_edge,$cs_gel_edge,\"$OUT_DIR/Cs137_no_vs_gel_overlay.png\",\"Optical gel\",\"#078A7A\")" \
    >"$OUT_DIR/Cs137_overlay.log" 2>&1

python3 "$SCRIPT_DIR/write_final_module_no_vs_gel_readme.py" "$OUT_DIR" "$DATA_ROOT"
python3 "$SCRIPT_DIR/make_final_module_no_vs_gel_summary_slide.py" "$OUT_DIR"

echo
echo "Final-module Gel comparison complete: $OUT_DIR"
echo "  Slide:  $OUT_DIR/final_module_no_coupling_vs_optical_gel_summary_slide.pptx"
echo "  Report: $OUT_DIR/README.md"
