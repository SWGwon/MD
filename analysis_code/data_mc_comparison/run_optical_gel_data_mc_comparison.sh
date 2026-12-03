#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
DATA_DIR="$REPO_DIR/data/final_module/optical_gel"
MC_DIR="$REPO_DIR/results/simulation/data_mc_optical_gel/20260819_current_geometry_20000evt"
OUTPUT_DIR="$REPO_DIR/results/data_mc/optical_gel/20260819_current_geometry_20000evt"
MACRO="$SCRIPT_DIR/compare_optical_gel_data_mc.C"
MANIFEST_WRITER="$SCRIPT_DIR/write_comparison_manifest.py"

usage() {
    cat <<'EOF'
Usage: run_optical_gel_data_mc_comparison.sh [options]

Options:
  --data-dir DIR    Directory containing Cs137_1hr_prod.root,
                    Co60_1hr_prod.root, and background_1hr_prod.root
  --mc-dir DIR      Directory containing the four current MC ROOT files and manifests
  --output-dir DIR  Analysis output directory
  -h, --help        Show this help

Primary MC condition: exact 2 L underfill.
Systematic MC condition: full fill.
The comparison is area-normalized and never makes an absolute-rate claim.
EOF
}

die() {
    echo "Error: $*" >&2
    exit 1
}

while (($#)); do
    case "$1" in
        --data-dir)
            (($# >= 2)) || die "--data-dir requires a value"
            DATA_DIR="$2"
            shift 2
            ;;
        --mc-dir)
            (($# >= 2)) || die "--mc-dir requires a value"
            MC_DIR="$2"
            shift 2
            ;;
        --output-dir)
            (($# >= 2)) || die "--output-dir requires a value"
            OUTPUT_DIR="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "unknown argument: $1"
            ;;
    esac
done

command -v root >/dev/null 2>&1 || die "ROOT is not available in PATH"
command -v python3 >/dev/null 2>&1 || die "python3 is not available in PATH"
command -v ps2pdf >/dev/null 2>&1 || die "ps2pdf is required for cropped vector PDF output"

CS_DATA="$DATA_DIR/Cs137_1hr_prod.root"
CO_DATA="$DATA_DIR/Co60_1hr_prod.root"
BACKGROUND_DATA="$DATA_DIR/background_1hr_prod.root"
CS_UNDERFILL_MC="$MC_DIR/Cs137_underfill_2L_mc.root"
CO_UNDERFILL_MC="$MC_DIR/Co60_underfill_2L_mc.root"
CS_FULL_FILL_MC="$MC_DIR/Cs137_mc.root"
CO_FULL_FILL_MC="$MC_DIR/Co60_mc.root"
CS_UNDERFILL_MANIFEST="$MC_DIR/Cs137_underfill_2L_mc.manifest.json"
CO_UNDERFILL_MANIFEST="$MC_DIR/Co60_underfill_2L_mc.manifest.json"
CS_FULL_FILL_MANIFEST="$MC_DIR/Cs137_mc.manifest.json"
CO_FULL_FILL_MANIFEST="$MC_DIR/Co60_mc.manifest.json"

for required in \
    "$MACRO" "$MANIFEST_WRITER" \
    "$CS_DATA" "$CO_DATA" "$BACKGROUND_DATA" \
    "$CS_UNDERFILL_MC" "$CO_UNDERFILL_MC" "$CS_FULL_FILL_MC" "$CO_FULL_FILL_MC" \
    "$CS_UNDERFILL_MANIFEST" "$CO_UNDERFILL_MANIFEST" \
    "$CS_FULL_FILL_MANIFEST" "$CO_FULL_FILL_MANIFEST"; do
    [[ -f "$required" ]] || die "required file not found: $required"
done

root_escape() {
    local value="$1"
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    printf '%s' "$value"
}

mkdir -p "$OUTPUT_DIR"

# ROOT runs from REPO_DIR. Relative arguments keep metrics portable while still
# allowing custom data/MC/output directories outside the repository.
relative_to_repo() {
    realpath --relative-to="$REPO_DIR" "$1"
}

ROOT_CALL="$(root_escape "$(relative_to_repo "$MACRO")")(\"$(root_escape "$(relative_to_repo "$CS_DATA")")\",\"$(root_escape "$(relative_to_repo "$CO_DATA")")\",\"$(root_escape "$(relative_to_repo "$BACKGROUND_DATA")")\",\"$(root_escape "$(relative_to_repo "$CS_UNDERFILL_MC")")\",\"$(root_escape "$(relative_to_repo "$CO_UNDERFILL_MC")")\",\"$(root_escape "$(relative_to_repo "$CS_FULL_FILL_MC")")\",\"$(root_escape "$(relative_to_repo "$CO_FULL_FILL_MC")")\",\"$(root_escape "$(relative_to_repo "$OUTPUT_DIR")")\")"

(
    cd "$REPO_DIR"
    root -l -b -q "$ROOT_CALL"
)

python3 "$MANIFEST_WRITER" \
    --repo "$REPO_DIR" \
    --output-dir "$OUTPUT_DIR" \
    --manifest "$OUTPUT_DIR/comparison_manifest.json" \
    --macro "$MACRO" \
    --wrapper "$SCRIPT_DIR/run_optical_gel_data_mc_comparison.sh" \
    --helper "$MANIFEST_WRITER" \
    --cs-data "$CS_DATA" \
    --co-data "$CO_DATA" \
    --background-data "$BACKGROUND_DATA" \
    --cs-underfill-mc "$CS_UNDERFILL_MC" \
    --co-underfill-mc "$CO_UNDERFILL_MC" \
    --cs-full-fill-mc "$CS_FULL_FILL_MC" \
    --co-full-fill-mc "$CO_FULL_FILL_MC" \
    --cs-underfill-manifest "$CS_UNDERFILL_MANIFEST" \
    --co-underfill-manifest "$CO_UNDERFILL_MANIFEST" \
    --cs-full-fill-manifest "$CS_FULL_FILL_MANIFEST" \
    --co-full-fill-manifest "$CO_FULL_FILL_MANIFEST"

echo "Comparison complete: $OUTPUT_DIR"
echo "Summary: $OUTPUT_DIR/RESULTS.md"
echo "Manifest: $OUTPUT_DIR/comparison_manifest.json"
