#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

if [[ $# -lt 1 || $# -gt 4 ]]; then
    echo "Usage: $0 OUTPUT_DIR [EVENTS=20000] [JOBS=16] [BASE_SEED=12260819]" >&2
    exit 2
fi

OUTPUT_DIR="$1"
EVENTS="${2:-20000}"
JOBS="${3:-16}"
BASE_SEED="${4:-12260819}"

if ! [[ "$EVENTS" =~ ^[1-9][0-9]*$ && "$JOBS" =~ ^[1-9][0-9]*$ && "$BASE_SEED" =~ ^[1-9][0-9]*$ ]]; then
    echo "Error: EVENTS, JOBS, and BASE_SEED must be positive integers." >&2
    exit 2
fi

mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR="$(cd "$OUTPUT_DIR" && pwd)"

run_one() {
    local macro="$1"
    local seed="$2"
    local output="$3"
    shift 3
    "$PROJECT_ROOT/simulation/run.sh" \
        --macro "$macro" \
        --events "$EVENTS" \
        --jobs "$JOBS" \
        --seed "$seed" \
        --output "$OUTPUT_DIR/$output" \
        --validation outntuple \
        --input "$PROJECT_ROOT/simulation/ratdb/MD" \
        "$@"
}

run_one \
    "$PROJECT_ROOT/simulation/macros/sources/cs137_top_surface.mac" \
    "$BASE_SEED" \
    Cs137_mc.root \
    --input "$PROJECT_ROOT/simulation/macros/md_detector.mac"

run_one \
    "$PROJECT_ROOT/simulation/macros/sources/co60_top_surface.mac" \
    "$((BASE_SEED + 1000000))" \
    Co60_mc.root \
    --input "$PROJECT_ROOT/simulation/macros/md_detector.mac"

run_one \
    "$SCRIPT_DIR/cs137_underfill_2L_top_surface.mac" \
    "$((BASE_SEED + 2000000))" \
    Cs137_underfill_2L_mc.root \
    --input "$PROJECT_ROOT/simulation/studies/ibd_fill_comparison/initialize_underfill_2L.mac"

run_one \
    "$SCRIPT_DIR/co60_underfill_2L_top_surface.mac" \
    "$((BASE_SEED + 3000000))" \
    Co60_underfill_2L_mc.root \
    --input "$PROJECT_ROOT/simulation/studies/ibd_fill_comparison/initialize_underfill_2L.mac"

echo "Generated four validated calibration samples in $OUTPUT_DIR"
