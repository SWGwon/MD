#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
INVOCATION_DIR="$(pwd -P)"

MACRO=""
EVENTS=""
JOBS=1
SEED=12345
OUTPUT=""
OUTPUT_EXPLICIT=0
WORKDIR="${INVOCATION_DIR}"
VALIDATION_MODE="root"
FORCE=0
KEEP_PARTS=0
AUTO_SETUP=1
declare -a INPUT_SPECS=()

usage() {
  cat <<'EOF'
Usage: simulation/run.sh --macro FILE --events N [options]

Run an arbitrary RAT macro over independently seeded worker processes. The
input macro configures the simulation but must not contain /run/beamOn; this
runner appends the exact worker event count.

Required:
  -m, --macro FILE       RAT macro to execute
  -n, --events N         Total events, divided exactly across workers

Options:
  -j, --jobs N           Independent RAT processes (default: 1)
  -s, --seed N           Base random seed; worker i uses N+i (default: 12345)
  -o, --output FILE      Merged ROOT file (default: unique results/simulation run)
      --workdir DIR      RAT process working directory (default: invocation dir)
      --input PATH       Additional input file/directory to hash; repeatable
      --validation MODE  root or outntuple (default: root)
      --force            Replace artifacts for the requested output
      --keep-parts       Keep per-worker ROOT shards
      --no-auto-setup    Fail if RAT-PAC is not already installed
  -h, --help             Show this help

Example:
  ./simulation/run.sh \
    --macro simulation/macros/examples/gamma_662kev.mac \
    --events 1000 --jobs 4 --validation outntuple \
    --input simulation/macros/md_detector.mac --input simulation/ratdb/MD
EOF
}

die() {
  echo "run: $*" >&2
  exit 1
}

need_value() {
  (($# >= 2)) || die "$1 requires a value"
}

resolve_existing() {
  local path="$1"
  if [[ "${path}" != /* ]]; then
    path="${INVOCATION_DIR}/${path}"
  fi
  realpath -e -- "${path}"
}

contains_beam_on() {
  awk '
    BEGIN { found = 0 }
    {
      line = $0
      sub(/^[[:space:]]*/, "", line)
      if (line !~ /^#/ && line ~ /^\/run\/beamOn([[:space:]]|$)/) found = 1
    }
    END { exit(found ? 0 : 1) }
  ' "$1"
}

directory_listing_hash() {
  find "$1" -type f -printf '%P\0' | sort -z | sha256sum | awk '{print $1}'
}

while (($#)); do
  case "$1" in
    -m|--macro)
      need_value "$@"
      MACRO="$2"
      shift 2
      ;;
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
    -o|--output)
      need_value "$@"
      OUTPUT="$2"
      OUTPUT_EXPLICIT=1
      shift 2
      ;;
    --workdir)
      need_value "$@"
      WORKDIR="$2"
      shift 2
      ;;
    --input)
      need_value "$@"
      INPUT_SPECS+=("$2")
      shift 2
      ;;
    --validation)
      need_value "$@"
      VALIDATION_MODE="$2"
      shift 2
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --keep-parts)
      KEEP_PARTS=1
      shift
      ;;
    --no-auto-setup)
      AUTO_SETUP=0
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

[[ -n "${MACRO}" ]] || die "--macro is required"
[[ -n "${EVENTS}" ]] || die "--events is required"
[[ "${EVENTS}" =~ ^[1-9][0-9]*$ ]] || die "events must be a positive integer"
[[ "${JOBS}" =~ ^[1-9][0-9]*$ ]] || die "jobs must be a positive integer"
[[ "${SEED}" =~ ^[1-9][0-9]*$ ]] || die "seed must be a positive integer"
[[ "${VALIDATION_MODE}" == "root" || "${VALIDATION_MODE}" == "outntuple" ]] \
  || die "validation mode must be 'root' or 'outntuple'"
command -v realpath >/dev/null 2>&1 || die "realpath (coreutils) is required"
command -v flock >/dev/null 2>&1 || die "flock (util-linux) is required"

MACRO_PATH="$(resolve_existing "${MACRO}")" \
  || die "macro does not exist: ${MACRO}"
[[ -f "${MACRO_PATH}" && -r "${MACRO_PATH}" ]] \
  || die "macro is not a readable regular file: ${MACRO_PATH}"
if [[ "${WORKDIR}" != /* ]]; then
  WORKDIR="${INVOCATION_DIR}/${WORKDIR}"
fi
WORKDIR="$(realpath -e -- "${WORKDIR}")" \
  || die "workdir does not exist: ${WORKDIR}"
[[ -d "${WORKDIR}" ]] || die "workdir is not a directory: ${WORKDIR}"

REQUESTED_JOBS="${JOBS}"
if ((JOBS > EVENTS)); then
  JOBS="${EVENTS}"
fi
if ((SEED + JOBS - 1 > 2147483646)); then
  die "worker seeds exceed the supported 32-bit range"
fi

declare -a DECLARED_INPUTS=()
declare -a DECLARED_DIRECTORIES=()
declare -A declared_seen=()
for input_spec in "${INPUT_SPECS[@]}"; do
  resolved_input="$(resolve_existing "${input_spec}")" \
    || die "declared input does not exist: ${input_spec}"
  if [[ -f "${resolved_input}" ]]; then
    [[ -r "${resolved_input}" ]] || die "declared input is not readable: ${resolved_input}"
    if [[ -z "${declared_seen[${resolved_input}]+x}" ]]; then
      DECLARED_INPUTS+=("${resolved_input}")
      declared_seen["${resolved_input}"]=1
    fi
  elif [[ -d "${resolved_input}" ]]; then
    DECLARED_DIRECTORIES+=("${resolved_input}")
    while IFS= read -r -d '' input_file; do
      [[ -r "${input_file}" ]] || die "declared input is not readable: ${input_file}"
      if [[ -z "${declared_seen[${input_file}]+x}" ]]; then
        DECLARED_INPUTS+=("${input_file}")
        declared_seen["${input_file}"]=1
      fi
    done < <(find "${resolved_input}" -type f -print0 | sort -z)
  else
    die "declared input is neither a regular file nor a directory: ${resolved_input}"
  fi
done

declare -a MACROS_TO_SCAN=("${MACRO_PATH}")
for input_file in "${DECLARED_INPUTS[@]}"; do
  if [[ "${input_file}" == *.mac ]]; then
    MACROS_TO_SCAN+=("${input_file}")
  fi
done
for macro_to_scan in "${MACROS_TO_SCAN[@]}"; do
  if contains_beam_on "${macro_to_scan}"; then
    die "active /run/beamOn found in ${macro_to_scan}; remove it because the runner supplies worker event counts"
  fi
done

# Avoid waiting on setup.sh's exclusive dependency lock when the locked
# installation is already valid (for example while the 3D viewer is open).
if ((AUTO_SETUP == 1)) && ! (source "${SCRIPT_DIR}/env.sh" >/dev/null 2>&1); then
  "${SCRIPT_DIR}/setup.sh"
fi
DEPS_ROOT="$(realpath -m "${RATPAC_DEPS_DIR:-${PROJECT_ROOT}/.deps/ratpac}")"
[[ -f "${DEPS_ROOT}/.md-ratpac-deps" ]] \
  || die "unrecognized dependency directory; run simulation/setup.sh"
exec {DEPENDENCY_LOCK_FD}>"${DEPS_ROOT}/setup.lock"
flock -s "${DEPENDENCY_LOCK_FD}"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/env.sh" \
  || die "RAT-PAC is not installed; run simulation/setup.sh"
command -v rat >/dev/null 2>&1 || die "rat is unavailable after environment setup"
command -v root >/dev/null 2>&1 || die "ROOT is unavailable after environment setup"
command -v python3 >/dev/null 2>&1 || die "Python 3.10+ is required"
python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' \
  || die "Python 3.10+ is required"

if [[ -z "${OUTPUT}" ]]; then
  macro_id="$(basename "${MACRO_PATH}")"
  macro_id="${macro_id%.*}"
  macro_id="$(printf '%s' "${macro_id}" | tr -cs '[:alnum:]_-' '_')"
  run_id="$(date -u +%Y%m%dT%H%M%SZ)_${macro_id}_${EVENTS}evt_s${SEED}"
  RUN_DIR="${PROJECT_ROOT}/results/simulation/runs/${run_id}"
  if [[ -e "${RUN_DIR}" ]]; then
    RUN_DIR="${RUN_DIR}_$$"
  fi
  OUTPUT="${RUN_DIR}/output.root"
else
  if [[ "${OUTPUT}" != /* ]]; then
    OUTPUT="${INVOCATION_DIR}/${OUTPUT}"
  fi
  OUTPUT="$(realpath -m -- "${OUTPUT}")"
  [[ "${OUTPUT}" == *.root ]] || die "output filename must end in .root"
  RUN_DIR="$(dirname "${OUTPUT}")"
fi

VALIDATION="${OUTPUT%.root}.validation.json"
MANIFEST="${OUTPUT%.root}.manifest.json"
if ((OUTPUT_EXPLICIT == 1)); then
  WORKERS_DIR="${OUTPUT%.root}.workers"
  MERGE_LOG="${OUTPUT%.root}.merge.log"
else
  WORKERS_DIR="${RUN_DIR}/workers"
  MERGE_LOG="${RUN_DIR}/merge.log"
fi

RUN_LOCK_ROOT="${DEPS_ROOT}/run-locks"
mkdir -p "${RUN_LOCK_ROOT}"
run_lock_key="$(printf '%s' "${OUTPUT}" | sha256sum | awk '{print $1}')"
exec {RUN_LOCK_FD}>"${RUN_LOCK_ROOT}/${run_lock_key}.lock"
flock -n "${RUN_LOCK_FD}" || die "another simulation is already using ${OUTPUT}"

artifacts=("${OUTPUT}" "${VALIDATION}" "${MANIFEST}" "${WORKERS_DIR}" "${MERGE_LOG}")
if ((FORCE == 0)); then
  for artifact in "${artifacts[@]}"; do
    [[ ! -e "${artifact}" ]] \
      || die "run artifact already exists: ${artifact} (use --force to replace it)"
  done
fi
mkdir -p "${RUN_DIR}"
if ((FORCE == 1)); then
  if [[ -e "${WORKERS_DIR}" && ! -f "${WORKERS_DIR}/.md-ratpac-workers" ]]; then
    die "refusing to remove an unrecognized worker directory: ${WORKERS_DIR}"
  fi
  rm -f "${OUTPUT}" "${VALIDATION}" "${MANIFEST}" "${MERGE_LOG}"
  if [[ -e "${WORKERS_DIR}" ]]; then
    rm -rf "${WORKERS_DIR}"
  fi
fi
mkdir -p "${WORKERS_DIR}"
printf 'created by simulation/run.sh\n' > "${WORKERS_DIR}/.md-ratpac-workers"

STAGED_OUTPUT="${WORKERS_DIR}/merged.root"
STAGED_VALIDATION="${WORKERS_DIR}/merged.validation.json"
STAGED_MANIFEST="${WORKERS_DIR}/merged.manifest.json"
MACRO_SNAPSHOT="${WORKERS_DIR}/input.mac"
cp -- "${MACRO_PATH}" "${MACRO_SNAPSHOT}"

declare -a TRACKED_INPUTS=(
  "${MACRO_PATH}"
  "${SCRIPT_DIR}/versions.env"
  "${SCRIPT_DIR}/env.sh"
  "${SCRIPT_DIR}/run.sh"
  "${SCRIPT_DIR}/validate_output.C"
  "${SCRIPT_DIR}/write_manifest.py"
)
if [[ -f "${SCRIPT_DIR}/patches/ratpac-2.1.3-modern-stack.patch" ]]; then
  TRACKED_INPUTS+=("${SCRIPT_DIR}/patches/ratpac-2.1.3-modern-stack.patch")
fi
TRACKED_INPUTS+=("${DECLARED_INPUTS[@]}")
declare -A tracked_seen=()
declare -A input_hash_before=()
declare -a UNIQUE_TRACKED_INPUTS=()
for input_file in "${TRACKED_INPUTS[@]}"; do
  if [[ -z "${tracked_seen[${input_file}]+x}" ]]; then
    UNIQUE_TRACKED_INPUTS+=("${input_file}")
    tracked_seen["${input_file}"]=1
    input_hash_before["${input_file}"]="$(sha256sum -- "${input_file}" | awk '{print $1}')"
  fi
done
snapshot_hash="$(sha256sum -- "${MACRO_SNAPSHOT}" | awk '{print $1}')"
[[ "${snapshot_hash}" == "${input_hash_before[${MACRO_PATH}]}" ]] \
  || die "user macro changed while its worker snapshot was being created"
declare -A directory_hash_before=()
for input_dir in "${DECLARED_DIRECTORIES[@]}"; do
  directory_hash_before["${input_dir}"]="$(directory_listing_hash "${input_dir}")"
done

verify_inputs_unchanged() {
  local input_file input_hash_after input_dir
  for input_file in "${UNIQUE_TRACKED_INPUTS[@]}"; do
    [[ -f "${input_file}" ]] \
      || die "simulation input disappeared while the run was active: ${input_file}"
    input_hash_after="$(sha256sum -- "${input_file}" | awk '{print $1}')"
    [[ "${input_hash_after}" == "${input_hash_before[${input_file}]}" ]] \
      || die "simulation input changed while the run was active: ${input_file}"
  done
  for input_dir in "${DECLARED_DIRECTORIES[@]}"; do
    [[ -d "${input_dir}" ]] \
      || die "declared input directory disappeared while the run was active: ${input_dir}"
    [[ "$(directory_listing_hash "${input_dir}")" == "${directory_hash_before[${input_dir}]}" ]] \
      || die "declared input directory membership changed while the run was active: ${input_dir}"
  done
}

STARTED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
base_events=$((EVENTS / JOBS))
remainder=$((EVENTS % JOBS))
declare -a pids=()
declare -a parts=()
declare -a stdout_logs=()
declare -a worker_specs=()

cleanup_children() {
  local pid
  for pid in "${pids[@]}"; do
    if kill -0 "${pid}" 2>/dev/null; then
      kill -TERM "${pid}" 2>/dev/null || true
    fi
  done
}
trap cleanup_children EXIT
trap 'exit 130' INT TERM

echo "RAT macro parallel run"
echo "  macro:      ${MACRO_PATH}"
echo "  workdir:    ${WORKDIR}"
echo "  events:     ${EVENTS}"
echo "  workers:    ${JOBS} (requested ${REQUESTED_JOBS})"
echo "  seed range: ${SEED}..$((SEED + JOBS - 1))"
echo "  validation: ${VALIDATION_MODE}"
echo "  output:     ${OUTPUT}"

for ((i = 0; i < JOBS; ++i)); do
  worker_events="${base_events}"
  if ((i < remainder)); then
    worker_events=$((worker_events + 1))
  fi
  worker_seed=$((SEED + i))
  job_macro="${WORKERS_DIR}/worker_${i}.mac"
  part="${WORKERS_DIR}/worker_${i}.root"
  stdout_log="${WORKERS_DIR}/worker_${i}.stdout.log"
  rat_log="${WORKERS_DIR}/worker_${i}.rat.log"
  {
    printf '# generated by simulation/run.sh; user macros must not supply beamOn\n'
    printf '/run/beamOn %s\n' "${worker_events}"
  } > "${job_macro}"

  (
    cd "${WORKDIR}"
    exec rat -s "${worker_seed}" -o "${part}" -l "${rat_log}" \
      "${MACRO_SNAPSHOT}" "${job_macro}"
  ) > "${stdout_log}" 2>&1 &
  pids+=("$!")
  parts+=("${part}")
  stdout_logs+=("${stdout_log}")
  worker_specs+=(
    "${i}" "${worker_events}" "${worker_seed}" "${job_macro}" "${part}" \
    "${stdout_log}" "${rat_log}"
  )
done

failed=0
for i in "${!pids[@]}"; do
  if ! wait "${pids[${i}]}"; then
    echo "Worker ${i} failed. Last log lines:" >&2
    tail -n 40 "${stdout_logs[${i}]}" >&2 || true
    failed=1
  fi
done
pids=()
((failed == 0)) || die "one or more RAT workers failed; logs are in ${WORKERS_DIR}"

for part in "${parts[@]}"; do
  [[ -s "${part}" ]] || die "worker did not create a ROOT shard: ${part}"
done

if ((JOBS == 1)); then
  cp -- "${parts[0]}" "${STAGED_OUTPUT}"
  printf 'single worker: copied %s to staging output\n' "${parts[0]}" > "${MERGE_LOG}"
  MERGE_METHOD="copy"
else
  command -v hadd >/dev/null 2>&1 || die "hadd is required to merge worker shards"
  hadd -f "${STAGED_OUTPUT}" "${parts[@]}" > "${MERGE_LOG}" 2>&1 \
    || die "hadd failed; see ${MERGE_LOG}"
  MERGE_METHOD="hadd"
fi

RATPAC_PARALLEL_OUTPUT="${STAGED_OUTPUT}" \
RATPAC_EXPECTED_EVENTS="${EVENTS}" \
RATPAC_VALIDATION_MODE="${VALIDATION_MODE}" \
RATPAC_VALIDATION_JSON="${STAGED_VALIDATION}" \
  root -l -b -q "${SCRIPT_DIR}/validate_output.C"

verify_inputs_unchanged

FINISHED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
manifest_args=(
  --manifest "${STAGED_MANIFEST}"
  --output "${STAGED_OUTPUT}"
  --output-path "${OUTPUT}"
  --validation "${STAGED_VALIDATION}"
  --macro "${MACRO_PATH}"
  --macro-snapshot "${MACRO_SNAPSHOT}"
  --workdir "${WORKDIR}"
  --events "${EVENTS}"
  --jobs-requested "${REQUESTED_JOBS}"
  --jobs-used "${JOBS}"
  --seed "${SEED}"
  --validation-mode "${VALIDATION_MODE}"
  --merge-method "${MERGE_METHOD}"
  --merge-log "${MERGE_LOG}"
  --started-at "${STARTED_AT}"
  --finished-at "${FINISHED_AT}"
)
if ((KEEP_PARTS == 1)); then
  manifest_args+=(--keep-parts)
fi
for input_file in "${DECLARED_INPUTS[@]}"; do
  manifest_args+=(--input "${input_file}")
done
for ((i = 0; i < ${#worker_specs[@]}; i += 7)); do
  manifest_args+=(--worker "${worker_specs[@]:i:7}")
done
python3 "${SCRIPT_DIR}/write_manifest.py" "${manifest_args[@]}"
verify_inputs_unchanged

mv -- "${STAGED_OUTPUT}" "${OUTPUT}"
mv -- "${STAGED_VALIDATION}" "${VALIDATION}"
mv -- "${STAGED_MANIFEST}" "${MANIFEST}"

if ((KEEP_PARTS == 0)); then
  rm -f -- "${parts[@]}"
fi

echo
echo "Simulation complete:"
echo "  ROOT output: ${OUTPUT}"
echo "  validation:  ${VALIDATION}"
echo "  manifest:    ${MANIFEST}"
echo "  worker logs: ${WORKERS_DIR}"
