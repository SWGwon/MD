#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_ROOT="${1:-/home/sgwon/MD/data/optical_test}"
RUN_TAG="$(date +%Y%m%d_%H%M%S)"
OUT_DIR="${2:-$SCRIPT_DIR/../../results/compton_edge/optical_coupling_comparison_repro_$RUN_TAG}"

conditions=(no_coupling optical_gel optical_pad)
sources=(Co60 Cs137)

condition_dir() {
    case "$1" in
        no_coupling) printf '%s/without_optical' "$DATA_ROOT" ;;
        optical_gel) printf '%s/with_optical_gel' "$DATA_ROOT" ;;
        optical_pad) printf '%s/with_optical_pad' "$DATA_ROOT" ;;
        *) echo "Error: unknown condition: $1" >&2; exit 2 ;;
    esac
}

condition_label() {
    case "$1" in
        no_coupling) printf 'no coupling' ;;
        optical_gel) printf 'optical gel' ;;
        optical_pad) printf 'optical pad' ;;
        *) echo "Error: unknown condition: $1" >&2; exit 2 ;;
    esac
}

for condition in "${conditions[@]}"; do
    dir="$(condition_dir "$condition")"
    for file in Co60_1hr_prod.root Cs137_1hr_prod.root background_1hr_prod.root; do
        [[ -f "$dir/$file" ]] || {
            echo "Error: required input file not found: $dir/$file" >&2
            exit 1
        }
    done
done

for required in \
    run_compton_edge_analysis.sh \
    run_compton_edge_fit.sh \
    run_compton_edge_scan.sh \
    compare_optical_coupling_histograms.C \
    make_optical_coupling_summary_slide.py; do
    [[ -f "$SCRIPT_DIR/$required" ]] || {
        echo "Error: required analysis file not found: $SCRIPT_DIR/$required" >&2
        exit 1
    }
done

if [[ -d "$OUT_DIR" ]] && find "$OUT_DIR" -mindepth 1 -maxdepth 1 -print -quit | grep -q .; then
    echo "Error: output directory is not empty: $OUT_DIR" >&2
    echo "Choose a fresh directory so stale files cannot be mistaken for new results." >&2
    exit 1
fi
mkdir -p "$OUT_DIR"

run_spectrum() {
    local source="$1"
    local condition="$2"
    local dir label prefix
    dir="$(condition_dir "$condition")"
    label="$(condition_label "$condition")"
    prefix="${source}_${condition}_wide"

    "$SCRIPT_DIR/run_compton_edge_analysis.sh" \
        -d "$dir" \
        -s "${source}_1hr_prod.root" \
        -b background_1hr_prod.root \
        -O "$OUT_DIR" \
        -o "$prefix" \
        -L "$source, $label" \
        -g 1.0e7 -B -1 -q 1.0 -c 125.0e6 \
        -x 0 -X 1200 -n 1200 -C 0,1
}

for source in "${sources[@]}"; do
    for condition in "${conditions[@]}"; do
        run_spectrum "$source" "$condition"
    done
done

run_fit_and_scan() {
    local source="$1"
    local condition="$2"
    local xmin="$3"
    local xmax="$4"
    local hist="$OUT_DIR/${source}_${condition}_wide_histograms.root"
    local prefix="$OUT_DIR/${source}_${condition}_edge"

    "$SCRIPT_DIR/run_compton_edge_fit.sh" \
        -i "$hist" -x "$xmin" -X "$xmax" \
        -o "$prefix" -M erfc_gaussian -S "$source"
    "$SCRIPT_DIR/run_compton_edge_scan.sh" \
        -i "$hist" -x "$xmin" -X "$xmax" \
        -o "$prefix" -M erfc_gaussian -S "$source" -F 0.10
}

# The gel/pad windows scale the no-coupling window by the corresponding
# full-spectrum P90 shift, rounded to convenient NPE boundaries.
run_fit_and_scan Co60 no_coupling 100 400
run_fit_and_scan Co60 optical_gel 210 840
run_fit_and_scan Co60 optical_pad 125 500
run_fit_and_scan Cs137 no_coupling 40 180
run_fit_and_scan Cs137 optical_gel 80 370
run_fit_and_scan Cs137 optical_pad 50 220

root_escape() {
    local value="$1"
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    printf '"%s"' "$value"
}

tree_value() {
    local file="$1"
    local expression="$2"
    local tag="$3"
    local root_expression value
    root_expression="$(printf 'TFile f(%s); auto *t=(TTree*)f.Get("phys_tree"); if (!t) { gSystem->Exit(2); } printf("%s %%.12f\\n",%s);' \
        "$(root_escape "$file")" "$tag" "$expression")"
    value="$(root -l -b -q -e "$root_expression" | awk -v tag="$tag" '$1 == tag { print $2; exit }')"
    [[ -n "$value" ]] || {
        echo "Error: could not read $tag from $file" >&2
        exit 1
    }
    printf '%s' "$value"
}

declare -A elapsed entries trigger_rate
for source in "${sources[@]}"; do
    for condition in "${conditions[@]}"; do
        file="$(condition_dir "$condition")/${source}_1hr_prod.root"
        key="${source}:${condition}"
        elapsed["$key"]="$(tree_value "$file" '(t->GetMaximum("SyncTime_TTT")-t->GetMinimum("SyncTime_TTT"))/125.0e6' TTT_SPAN)"
        entries["$key"]="$(tree_value "$file" 'double(t->GetEntries())' ENTRIES)"
        trigger_rate["$key"]="$(awk -v n="${entries[$key]}" -v s="${elapsed[$key]}" 'BEGIN { printf "%.9f", n/s }')"
    done
done

metadata_file="$OUT_DIR/acquisition_metadata.tsv"
printf 'source\tcondition\telapsed_seconds\tentries\ttrigger_rate_hz\n' > "$metadata_file"
for source in "${sources[@]}"; do
    for condition in "${conditions[@]}"; do
        key="${source}:${condition}"
        printf '%s\t%s\t%s\t%.0f\t%s\n' \
            "$source" "$condition" "${elapsed[$key]}" "${entries[$key]}" "${trigger_rate[$key]}" \
            >> "$metadata_file"
    done
done

run_three_way_compare() {
    local source="$1"
    local total_min="$2"
    local total_max="$3"
    local channel_min="$4"
    local channel_max="$5"
    local source_label="$6"
    local no_hist="$OUT_DIR/${source}_no_coupling_wide_histograms.root"
    local gel_hist="$OUT_DIR/${source}_optical_gel_wide_histograms.root"
    local pad_hist="$OUT_DIR/${source}_optical_pad_wide_histograms.root"
    local prefix="$OUT_DIR/${source}_coupling_comparison"
    local call

    call="$(printf '%s(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)' \
        "$SCRIPT_DIR/compare_optical_coupling_histograms.C" \
        "$(root_escape "$no_hist")" \
        "$(root_escape "$gel_hist")" \
        "$(root_escape "$pad_hist")" \
        "${elapsed["$source:no_coupling"]}" \
        "${elapsed["$source:optical_gel"]}" \
        "${elapsed["$source:optical_pad"]}" \
        "$(root_escape "$prefix")" \
        "$total_min" "$total_max" "$channel_min" "$channel_max" \
        "$(root_escape "$source_label")")"
    root -l -b -q "$call"
}

run_three_way_compare Co60 50 1000 50 600 Co-60
run_three_way_compare Cs137 30 500 30 350 Cs-137

python3 "$SCRIPT_DIR/make_optical_coupling_summary_slide.py" "$OUT_DIR"

echo
echo "Optical-coupling comparison complete"
echo "  Results:  $OUT_DIR"
echo "  Metadata: $metadata_file"
echo "  Slide:    $OUT_DIR/optical_coupling_Co60_Cs137_summary_slide.pptx"
