#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR="${1:-/home/sgwon/MD/data/final_module/optical_pad}"
OUT_DIR="${2:-$SCRIPT_DIR/../../results/compton_edge/final_module_optical_pad_$(date +%Y%m%d_%H%M%S)}"

mkdir -p "$OUT_DIR"

if find "$OUT_DIR" -mindepth 1 -maxdepth 1 -type f -print -quit | grep -q .; then
    echo "Error: output directory is not empty: $OUT_DIR" >&2
    echo "Use a new directory or remove the previous generated results explicitly." >&2
    exit 1
fi

run_source() {
    local source="$1"
    local input="$2"
    local xmax="$3"
    local bins="$4"

    "$SCRIPT_DIR/run_compton_edge_analysis.sh" \
        -d "$DATA_DIR" \
        -s "$input" \
        -b background_1hr_prod.root \
        -O "$OUT_DIR" \
        -o "${source}_optical_pad" \
        -L "$source (new final module, optical pad)" \
        -g 1.0e7 \
        -B -1 \
        -q 1.0 \
        -c 125.0e6 \
        -C 0,1 \
        -x 0 \
        -X "$xmax" \
        -n "$bins"
}

run_zoom() {
    local source="$1"
    local input="$2"
    local xmax="$3"
    local bins="$4"

    "$SCRIPT_DIR/run_compton_edge_analysis.sh" \
        -d "$DATA_DIR" \
        -s "$input" \
        -b background_1hr_prod.root \
        -O "$OUT_DIR" \
        -o "${source}_zoom" \
        -L "$source (new final module, optical pad)" \
        -g 1.0e7 \
        -B -1 \
        -q 1.0 \
        -c 125.0e6 \
        -C 0,1 \
        -x 0 \
        -X "$xmax" \
        -n "$bins"
}

run_source Co60 Co60_1hr_prod.root 1500 750 &
pid_co=$!
run_source Cs137 Cs137_1hr_prod.root 800 800 &
pid_cs=$!
run_zoom Co60 Co60_1hr_prod.root 220 110 &
pid_co_zoom=$!
run_zoom Cs137 Cs137_1hr_prod.root 100 100 &
pid_cs_zoom=$!
wait "$pid_co"
wait "$pid_cs"
wait "$pid_co_zoom"
wait "$pid_cs_zoom"

# The new spectra do not pass the repository's production edge-fit quality
# criteria.  Generate the least-biased local erfc fits as diagnostics; the
# slide generator labels them as empirical/model-dependent rather than as
# validated Compton-edge calibrations.
"$SCRIPT_DIR/run_compton_edge_fit.sh" \
    -i "$OUT_DIR/Co60_zoom_histograms.root" \
    -x 65 -X 140 -o "$OUT_DIR/Co60_empirical_edge_zoom" \
    -M erfc_linear -S Co60 &
pid_co_fit=$!
"$SCRIPT_DIR/run_compton_edge_fit.sh" \
    -i "$OUT_DIR/Cs137_zoom_histograms.root" \
    -x 34 -X 70 -o "$OUT_DIR/Cs137_empirical_edge_zoom" \
    -M erfc_linear -S Cs137 &
pid_cs_fit=$!
wait "$pid_co_fit"
wait "$pid_cs_fit"

"$SCRIPT_DIR/run_compton_edge_scan.sh" \
    -i "$OUT_DIR/Co60_zoom_histograms.root" \
    -x 65 -X 140 -o "$OUT_DIR/Co60_empirical_edge" \
    -M erfc_linear -S Co60 -F 0.10 &
pid_co_scan=$!
"$SCRIPT_DIR/run_compton_edge_scan.sh" \
    -i "$OUT_DIR/Cs137_zoom_histograms.root" \
    -x 34 -X 70 -o "$OUT_DIR/Cs137_empirical_edge" \
    -M erfc_linear -S Cs137 -F 0.10 &
pid_cs_scan=$!
wait "$pid_co_scan"
wait "$pid_cs_scan"

root -l -b -q \
    "$SCRIPT_DIR/summarize_final_module_optical_pad.C(\"$OUT_DIR/Co60_optical_pad_histograms.root\",\"$OUT_DIR/Cs137_optical_pad_histograms.root\",\"$OUT_DIR/final_module_optical_pad_metrics.txt\")"

co_edge="$(awk '$1 == "edge" {print $2}' "$OUT_DIR/Co60_empirical_edge_zoom_compton_edge_fit.txt")"
cs_edge="$(awk '$1 == "edge" {print $2}' "$OUT_DIR/Cs137_empirical_edge_zoom_compton_edge_fit.txt")"
co_rms="$(awk '$1 == "edge_rms" {print $2}' "$OUT_DIR/Co60_empirical_edge_compton_edge_scan.txt")"
cs_rms="$(awk '$1 == "edge_rms" {print $2}' "$OUT_DIR/Cs137_empirical_edge_compton_edge_scan.txt")"

root -l -b -q \
    "$SCRIPT_DIR/plot_final_module_edge_focus.C(\"$OUT_DIR/Co60_zoom_histograms.root\",\"$OUT_DIR/Co60_empirical_edge_zoom_compton_edge_fit.root\",\"Co-60 final module (optical pad)\",220,$co_edge,$co_rms,\"$OUT_DIR/Co60_edge_focus.png\")" &
pid_co_focus=$!
root -l -b -q \
    "$SCRIPT_DIR/plot_final_module_edge_focus.C(\"$OUT_DIR/Cs137_zoom_histograms.root\",\"$OUT_DIR/Cs137_empirical_edge_zoom_compton_edge_fit.root\",\"Cs-137 final module (optical pad)\",100,$cs_edge,$cs_rms,\"$OUT_DIR/Cs137_edge_focus.png\")" &
pid_cs_focus=$!
wait "$pid_co_focus"
wait "$pid_cs_focus"

"$SCRIPT_DIR/make_final_module_optical_pad_summary_slide.py" "$OUT_DIR"
"$SCRIPT_DIR/write_final_module_optical_pad_readme.py" "$OUT_DIR"

echo "Full analysis and one-slide summary written to: $OUT_DIR"
