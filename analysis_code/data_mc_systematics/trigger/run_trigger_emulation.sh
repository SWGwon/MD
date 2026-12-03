#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../../.." && pwd)"
SOURCE="$SCRIPT_DIR/trigger_emulation.cpp"
VALIDATOR="$SCRIPT_DIR/validate_trigger_emulation.py"
BINARY="${TMPDIR:-/tmp}/md-trigger-emulation-${UID}"
DEFAULT_OUTPUT="$SCRIPT_DIR/../../../results/data_mc/trigger_emulation/current_geometry_20000evt"

command -v root-config >/dev/null 2>&1 || {
    echo "Error: root-config is not available in PATH" >&2
    exit 1
}
command -v c++ >/dev/null 2>&1 || {
    echo "Error: a C++ compiler is not available in PATH" >&2
    exit 1
}
command -v python3 >/dev/null 2>&1 || {
    echo "Error: python3 is not available in PATH" >&2
    exit 1
}

# Keep compiler products outside the repository. Recompile deliberately so the
# executable always corresponds to the checked source.
c++ -O2 -Wall -Wextra -pedantic \
    $(root-config --cflags) "$SOURCE" -o "$BINARY" $(root-config --libs)

# Help is handled entirely by the executable and intentionally creates no
# output files, so do not invoke the output validator for this path.
for arg in "$@"; do
    if [[ "$arg" == "-h" || "$arg" == "--help" ]]; then
        exec "$BINARY" "$@"
    fi
done

has_output=0
args=("$@")
for arg in "${args[@]}"; do
    if [[ "$arg" == "--output-dir" ]]; then
        has_output=1
        break
    fi
done

if ((has_output)); then
    run_args=("${args[@]}")
else
    run_args=(--output-dir "$DEFAULT_OUTPUT" "${args[@]}")
fi

(
    cd "$REPO_DIR"
    "$BINARY" "${run_args[@]}"
)

output_dir="$DEFAULT_OUTPUT"
for ((i = 0; i < ${#run_args[@]}; ++i)); do
    if [[ "${run_args[i]}" == "--output-dir" ]]; then
        output_dir="${run_args[i + 1]}"
        break
    fi
done
if [[ "$output_dir" != /* ]]; then
    output_dir="$REPO_DIR/$output_dir"
fi

(
    # Input paths recorded in the analysis JSON are repository-relative.
    # Validate from the repository so the wrapper works from any directory.
    cd "$REPO_DIR"
    python3 "$VALIDATOR" \
        --json "$output_dir/trigger_emulation.json" \
        --tsv "$output_dir/trigger_emulation.tsv" \
        --output "$output_dir/validation.json"
)

echo "Validated outputs: $output_dir"
