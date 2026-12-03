#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIMULATION_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
PROJECT_ROOT="$(cd "${SIMULATION_DIR}/.." && pwd)"

EVENTS=100000
JOBS=16
SEED=20260814
OUTPUT_DIR=""
CHECK_GEOMETRY=1

usage() {
  cat <<'EOF'
Usage: run_comparison.sh [options]

Compare full Gd-LS fill with an exactly 2 L-underfilled target using
prompt-only positrons sampled from RAT-PAC IBD[default]. The underfill creates
an 11.764705882353 mm top headspace in the ideal level geometry.

Options:
  -n, --events N       Events per configuration (default: 100000)
  -j, --jobs N         RAT worker processes per run (default: 16)
  -s, --seed N         Full-fill base seed (default: 20260814)
  -o, --output-dir DIR Fresh result directory (default: timestamped)
      --skip-geometry-check
                       Skip the two high-resolution overlap checks
  -h, --help           Show this help
EOF
}

die() {
  echo "ibd-fill-comparison: $*" >&2
  exit 1
}

need_value() {
  (($# >= 2)) || die "$1 requires a value"
}

while (($#)); do
  case "$1" in
    -n|--events)
      need_value "$@"
      EVENTS="$2"
      shift 2
      ;;
    -j|--jobs)
      need_value "$@"
      JOBS="$2"
      shift 2
      ;;
    -s|--seed)
      need_value "$@"
      SEED="$2"
      shift 2
      ;;
    -o|--output-dir)
      need_value "$@"
      OUTPUT_DIR="$2"
      shift 2
      ;;
    --skip-geometry-check)
      CHECK_GEOMETRY=0
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "unknown option: $1"
      ;;
  esac
done

[[ "${EVENTS}" =~ ^[1-9][0-9]*$ ]] || die "events must be a positive integer"
[[ "${JOBS}" =~ ^[1-9][0-9]*$ ]] || die "jobs must be a positive integer"
[[ "${SEED}" =~ ^[1-9][0-9]*$ ]] || die "seed must be a positive integer"
UNDERFILL_SEED=$((SEED + 1000000))
((UNDERFILL_SEED + JOBS - 1 <= 2147483646)) \
  || die "seed range exceeds RAT-PAC's supported 32-bit range"

if [[ -z "${OUTPUT_DIR}" ]]; then
  run_tag="$(date -u +%Y%m%dT%H%M%SZ)"
  OUTPUT_DIR="${PROJECT_ROOT}/results/simulation/ibd_fill_comparison/${run_tag}_${EVENTS}evt"
elif [[ "${OUTPUT_DIR}" != /* ]]; then
  OUTPUT_DIR="$(pwd -P)/${OUTPUT_DIR}"
fi
OUTPUT_DIR="$(realpath -m -- "${OUTPUT_DIR}")"
for protected_input_dir in \
  "$(realpath -e -- "${SCRIPT_DIR}")" \
  "$(realpath -e -- "${SIMULATION_DIR}/ratdb/MD")"; do
  if [[ "${OUTPUT_DIR}" == "${protected_input_dir}" \
        || "${OUTPUT_DIR}" == "${protected_input_dir}/"* ]]; then
    die "output directory must not be inside declared input directory: ${protected_input_dir}"
  fi
done
if [[ -e "${OUTPUT_DIR}" ]] && find "${OUTPUT_DIR}" -mindepth 1 -print -quit | grep -q .; then
  die "output directory is not empty: ${OUTPUT_DIR}"
fi
mkdir -p "${OUTPUT_DIR}"

if ((CHECK_GEOMETRY == 1)); then
  "${SCRIPT_DIR}/check_configurations.sh"
fi

FULL_OUTPUT="${OUTPUT_DIR}/full_fill.root"
UNDERFILL_OUTPUT="${OUTPUT_DIR}/underfill_2L.root"

run_configuration() {
  local macro="$1"
  local events="$2"
  local jobs="$3"
  local seed="$4"
  local output="$5"

  "${SIMULATION_DIR}/run.sh" \
    --macro "${macro}" \
    --events "${events}" \
    --jobs "${jobs}" \
    --seed "${seed}" \
    --output "${output}" \
    --validation outntuple \
    --input "${SCRIPT_DIR}/initialize_full.mac" \
    --input "${SCRIPT_DIR}/initialize_underfill_2L.mac" \
    --input "${SCRIPT_DIR}/ibd_prompt.mac" \
    --input "${SIMULATION_DIR}/ratdb/MD"
}

echo "Running full-fill configuration (${EVENTS} events, seed ${SEED})"
run_configuration "${SCRIPT_DIR}/full_fill.mac" "${EVENTS}" "${JOBS}" \
  "${SEED}" "${FULL_OUTPUT}"

echo "Running 2 L-underfill configuration (${EVENTS} events, seed ${UNDERFILL_SEED})"
run_configuration "${SCRIPT_DIR}/underfill_2L.mac" "${EVENTS}" "${JOBS}" \
  "${UNDERFILL_SEED}" "${UNDERFILL_OUTPUT}"

# shellcheck disable=SC1091
source "${SIMULATION_DIR}/env.sh"

root_quote() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  printf '"%s"' "${value}"
}

analysis_call="${SCRIPT_DIR}/compare_npe.C($(root_quote "${FULL_OUTPUT}"),$(root_quote "${UNDERFILL_OUTPUT}"),$(root_quote "${OUTPUT_DIR}/comparison"))"
root -l -b -q "${analysis_call}"

{
  printf 'events_per_configuration\t%s\n' "${EVENTS}"
  printf 'jobs\t%s\n' "${JOBS}"
  printf 'full_seed\t%s\n' "${SEED}"
  printf 'underfill_seed\t%s\n' "${UNDERFILL_SEED}"
  printf 'full_output\t%s\n' "${FULL_OUTPUT}"
  printf 'underfill_output\t%s\n' "${UNDERFILL_OUTPUT}"
} > "${OUTPUT_DIR}/run_parameters.tsv"

python3 "${SCRIPT_DIR}/write_comparison_manifest.py" \
  --full-manifest "${OUTPUT_DIR}/full_fill.manifest.json" \
  --underfill-manifest "${OUTPUT_DIR}/underfill_2L.manifest.json" \
  --full-root "${FULL_OUTPUT}" \
  --underfill-root "${UNDERFILL_OUTPUT}" \
  --run-parameters "${OUTPUT_DIR}/run_parameters.tsv" \
  --artifact comparison_source "${SCRIPT_DIR}/compare_npe.C" \
  --artifact comparison_json "${OUTPUT_DIR}/comparison.json" \
  --artifact comparison_tsv "${OUTPUT_DIR}/comparison.tsv" \
  --artifact comparison_root "${OUTPUT_DIR}/comparison.root" \
  --artifact comparison_png "${OUTPUT_DIR}/comparison.png" \
  --artifact comparison_pdf "${OUTPUT_DIR}/comparison.pdf" \
  --output "${OUTPUT_DIR}/comparison.manifest.json"

echo
echo "IBD fill-level comparison complete"
echo "  Results: ${OUTPUT_DIR}"
echo "  Summary: ${OUTPUT_DIR}/comparison.json"
echo "  Plot:    ${OUTPUT_DIR}/comparison.pdf"
echo "  Manifest: ${OUTPUT_DIR}/comparison.manifest.json"
