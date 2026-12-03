#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_DEPS_ROOT="${PROJECT_ROOT}/.deps/ratpac"
DEPS_ROOT="$(realpath -m "${RATPAC_DEPS_DIR:-${DEFAULT_DEPS_ROOT}}")"
SOURCE_DIR="${DEPS_ROOT}/src"
BUILD_DIR="${DEPS_ROOT}/build"
INSTALL_DIR="${DEPS_ROOT}/install"
STACK_DIR="${DEPS_ROOT}/stack"
PATCH_FILE="${SCRIPT_DIR}/patches/ratpac-2.1.3-modern-stack.patch"

# shellcheck disable=SC1091
source "${SCRIPT_DIR}/versions.env"

JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
FORCE=0
BOOTSTRAP_DEPS=auto

usage() {
  cat <<'EOF'
Usage: simulation/setup.sh [options]

Build the locked MD-compatible RAT-PAC into .deps/ratpac/install.

Options:
  -j, --jobs N             Parallel build jobs (default: all CPUs)
      --force              Recreate the RAT-PAC source/build/install trees
      --bootstrap-deps     Build ROOT and Geant4 locally when unavailable
      --no-bootstrap-deps  Fail instead of building missing ROOT/Geant4
  -h, --help               Show this help

Environment:
  RATPAC_DEPS_DIR  Override the project-local dependency directory
  RATPAC_SOURCE    Use an existing clean/mirrored ratpac-two Git repository
EOF
}

die() {
  echo "setup: $*" >&2
  exit 1
}

version_ge() {
  [[ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" == "$2" ]]
}

require_positive_integer() {
  [[ "$2" =~ ^[1-9][0-9]*$ ]] || die "$1 must be a positive integer (got '$2')"
}

source_relaxed() {
  local had_nounset=0
  if [[ "$-" == *u* ]]; then
    had_nounset=1
    set +u
  fi
  # shellcheck disable=SC1090
  source "$1"
  if [[ ${had_nounset} -eq 1 ]]; then
    set -u
  fi
}

write_install_lock() {
  local temporary_lock="${DEPS_ROOT}/install.lock.tmp.$$"
  {
    printf 'ratpac_ref=%s\n' "${RATPAC_REF}"
    printf 'ratpac_version=%s\n' "${RATPAC_EXPECTED_VERSION}"
    printf 'root_version=%s\n' "$(root-config --version)"
    printf 'geant4_version=%s\n' "$(geant4-config --version)"
    printf 'cmake_version=%s\n' "$(cmake --version | awk 'NR == 1 {print $3}')"
    printf 'compiler_version=%s\n' "$(c++ -dumpfullversion -dumpversion)"
    printf 'patch_sha256=%s\n' "$(sha256sum "${PATCH_FILE}" | awk '{print $1}')"
  } > "${temporary_lock}"
  mv "${temporary_lock}" "${DEPS_ROOT}/install.lock"
}

install_matches_lock() {
  local lock_file="${DEPS_ROOT}/install.lock"
  [[ -f "${lock_file}" ]] || return 1
  grep -Fxq "ratpac_ref=${RATPAC_REF}" "${lock_file}" || return 1
  grep -Fxq "ratpac_version=${RATPAC_EXPECTED_VERSION}" "${lock_file}" || return 1
  grep -Fxq "root_version=$(root-config --version)" "${lock_file}" || return 1
  grep -Fxq "geant4_version=$(geant4-config --version)" "${lock_file}" || return 1
  grep -Fxq "cmake_version=$(cmake --version | awk 'NR == 1 {print $3}')" \
    "${lock_file}" || return 1
  grep -Fxq "compiler_version=$(c++ -dumpfullversion -dumpversion)" \
    "${lock_file}" || return 1
  grep -Fxq \
    "patch_sha256=$(sha256sum "${PATCH_FILE}" | awk '{print $1}')" \
    "${lock_file}" || return 1
}

while (($#)); do
  case "$1" in
    -j|--jobs)
      (($# >= 2)) || die "$1 requires a value"
      JOBS="$2"
      shift 2
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --bootstrap-deps)
      BOOTSTRAP_DEPS=yes
      shift
      ;;
    --no-bootstrap-deps)
      BOOTSTRAP_DEPS=no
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
require_positive_integer jobs "${JOBS}"

command -v flock >/dev/null 2>&1 || die "flock (util-linux) is required"
case "${DEPS_ROOT}" in
  /|"${PROJECT_ROOT}"|"${SCRIPT_DIR}")
    die "unsafe RATPAC_DEPS_DIR: ${DEPS_ROOT}"
    ;;
esac
if [[ -e "${DEPS_ROOT}" && ! -d "${DEPS_ROOT}" ]]; then
  die "dependency path is not a directory: ${DEPS_ROOT}"
fi
mkdir -p "${DEPS_ROOT}"
DEPS_MARKER="${DEPS_ROOT}/.md-ratpac-deps"
if [[ ! -f "${DEPS_MARKER}" ]]; then
  if [[ "${DEPS_ROOT}" != "${DEFAULT_DEPS_ROOT}" && \
        -n "$(find "${DEPS_ROOT}" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    die "refusing to use a non-empty unrecognized RATPAC_DEPS_DIR: ${DEPS_ROOT}"
  fi
  printf 'created by simulation/setup.sh\n' > "${DEPS_MARKER}"
fi
exec {SETUP_LOCK_FD}>"${DEPS_ROOT}/setup.lock"
flock "${SETUP_LOCK_FD}"

load_system_environments() {
  if [[ -f "${STACK_DIR}/env.sh" ]]; then
    source_relaxed "${STACK_DIR}/env.sh"
  else
    if ! command -v root-config >/dev/null 2>&1 && [[ -f /usr/local/bin/thisroot.sh ]]; then
      source_relaxed /usr/local/bin/thisroot.sh
    fi
    if [[ -f /usr/local/bin/geant4.sh ]]; then
      source_relaxed /usr/local/bin/geant4.sh
    fi
  fi
}

dependencies_ok() {
  command -v git >/dev/null 2>&1 || return 1
  command -v c++ >/dev/null 2>&1 || return 1
  command -v python3 >/dev/null 2>&1 || return 1
  command -v cmake >/dev/null 2>&1 || return 1
  command -v root-config >/dev/null 2>&1 || return 1
  command -v geant4-config >/dev/null 2>&1 || return 1
  geant4-config --check-datasets >/dev/null 2>&1 || return 1

  local cmake_version root_version geant4_version
  cmake_version="$(cmake --version | awk 'NR == 1 {print $3}')"
  root_version="$(root-config --version)"
  geant4_version="$(geant4-config --version)"
  version_ge "${cmake_version}" "${CMAKE_MIN_VERSION}" || return 1
  version_ge "${root_version}" "${ROOT_MIN_VERSION}" || return 1
  version_ge "${geant4_version}" "${GEANT4_MIN_VERSION}" || return 1
  python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' || return 1
}

bootstrap_dependencies() {
  command -v git >/dev/null 2>&1 || die "git is required to bootstrap dependencies"
  mkdir -p "${DEPS_ROOT}"
  if [[ ! -d "${STACK_DIR}/.git" ]]; then
    echo "Cloning the official ratpac-setup helper..."
    git clone "${RATPAC_SETUP_REPOSITORY}" "${STACK_DIR}"
  fi
  if ! git -C "${STACK_DIR}" cat-file -e "${RATPAC_SETUP_REF}^{commit}" 2>/dev/null; then
    git -C "${STACK_DIR}" fetch origin "${RATPAC_SETUP_REF}"
  fi
  git -C "${STACK_DIR}" checkout --detach "${RATPAC_SETUP_REF}"
  [[ "$(git -C "${STACK_DIR}" rev-parse HEAD)" == "${RATPAC_SETUP_REF}" ]] \
    || die "ratpac-setup checkout does not match ${RATPAC_SETUP_REF}"
  git -C "${STACK_DIR}" diff --quiet --ignore-submodules -- \
    || die "ratpac-setup has tracked local modifications"
  git -C "${STACK_DIR}" diff --cached --quiet --ignore-submodules -- \
    || die "ratpac-setup has staged local modifications"
  echo "Building project-local CMake, ROOT, and Geant4. This first install is large and can take a while."
  (
    cd "${STACK_DIR}"
    ./setup.sh --only cmake root geant4 -j"${JOBS}"
  )
  source_relaxed "${STACK_DIR}/env.sh"
}

load_system_environments
if ! dependencies_ok; then
  if [[ "${BOOTSTRAP_DEPS}" == no ]]; then
    die "need Git, a C++17 compiler, Python ${PYTHON_MIN_VERSION}+, CMake >= ${CMAKE_MIN_VERSION}, ROOT >= ${ROOT_MIN_VERSION}, and Geant4 >= ${GEANT4_MIN_VERSION} with its datasets"
  fi
  bootstrap_dependencies
  dependencies_ok || die "dependency bootstrap finished, but the required tools are still unavailable"
fi

if [[ ${FORCE} -eq 0 && -x "${INSTALL_DIR}/bin/rat" ]]; then
  source_relaxed "${INSTALL_DIR}/bin/ratpac.sh"
  if install_matches_lock && \
      rat --version 2>&1 | grep -Fq "version ${RATPAC_EXPECTED_VERSION}"; then
    echo "RAT-PAC ${RATPAC_EXPECTED_VERSION} is already installed at ${INSTALL_DIR}"
    exit 0
  fi
fi

PREVIOUS_LOCK="${DEPS_ROOT}/install.lock.previous.$$"
if [[ -f "${DEPS_ROOT}/install.lock" ]]; then
  cp "${DEPS_ROOT}/install.lock" "${PREVIOUS_LOCK}"
fi
rm -f "${DEPS_ROOT}/install.lock"
if [[ ${FORCE} -eq 1 ]]; then
  rm -rf "${SOURCE_DIR}" "${BUILD_DIR}"
else
  rm -rf "${BUILD_DIR}"
fi
mkdir -p "${DEPS_ROOT}"

if [[ ! -d "${SOURCE_DIR}/.git" ]]; then
  source_repo="${RATPAC_SOURCE:-}"
  if [[ -z "${source_repo}" && -d "${PROJECT_ROOT}/../renesim/install/ratpac-two/.git" ]]; then
    source_repo="${PROJECT_ROOT}/../renesim/install/ratpac-two"
    echo "Using the existing renesim checkout as an offline Git mirror."
  fi
  if [[ -n "${source_repo}" ]]; then
    git clone --no-checkout "${source_repo}" "${SOURCE_DIR}"
  else
    git clone --no-checkout "${RATPAC_REPOSITORY}" "${SOURCE_DIR}"
  fi
fi

git -C "${SOURCE_DIR}" checkout --detach "${RATPAC_REF}"
actual_ref="$(git -C "${SOURCE_DIR}" rev-parse HEAD)"
[[ "${actual_ref}" == "${RATPAC_REF}" ]] || die "checked out ${actual_ref}, expected ${RATPAC_REF}"
git -C "${SOURCE_DIR}" reset --hard "${RATPAC_REF}" >/dev/null
git -C "${SOURCE_DIR}" clean -fdx >/dev/null

if git -C "${SOURCE_DIR}" apply --check "${PATCH_FILE}"; then
  git -C "${SOURCE_DIR}" apply "${PATCH_FILE}"
else
  die "the locked compatibility patch no longer applies cleanly"
fi

echo "Configuring RAT-PAC ${RATPAC_EXPECTED_VERSION} (${RATPAC_REF:0:12})..."
cmake -S "${SOURCE_DIR}" -B "${BUILD_DIR}" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="${INSTALL_DIR}"
cmake --build "${BUILD_DIR}" --parallel "${JOBS}"

STAGE_ROOT="${DEPS_ROOT}/install-stage.$$"
STAGED_INSTALL="${STAGE_ROOT}${INSTALL_DIR}"
BACKUP_INSTALL="${DEPS_ROOT}/install-backup.$$"
rm -rf "${STAGE_ROOT}" "${BACKUP_INSTALL}"
mkdir -p "${STAGE_ROOT}"
DESTDIR="${STAGE_ROOT}" cmake --install "${BUILD_DIR}"
[[ -x "${STAGED_INSTALL}/bin/rat" ]] \
  || die "staged RAT-PAC install is missing its executable"

if [[ -e "${INSTALL_DIR}" ]]; then
  mv "${INSTALL_DIR}" "${BACKUP_INSTALL}"
fi
if ! mv "${STAGED_INSTALL}" "${INSTALL_DIR}"; then
  if [[ -e "${BACKUP_INSTALL}" ]]; then
    mv "${BACKUP_INSTALL}" "${INSTALL_DIR}"
  fi
  if [[ -f "${PREVIOUS_LOCK}" ]]; then
    mv "${PREVIOUS_LOCK}" "${DEPS_ROOT}/install.lock"
  fi
  die "failed to publish the staged RAT-PAC install"
fi
rm -rf "${STAGE_ROOT}"

source_relaxed "${INSTALL_DIR}/bin/ratpac.sh"
rat_version_output="$(rat --version 2>&1)"
if ! grep -Fq "version ${RATPAC_EXPECTED_VERSION}" <<<"${rat_version_output}"; then
  rm -rf "${INSTALL_DIR}"
  if [[ -e "${BACKUP_INSTALL}" ]]; then
    mv "${BACKUP_INSTALL}" "${INSTALL_DIR}"
  fi
  if [[ -f "${PREVIOUS_LOCK}" ]]; then
    mv "${PREVIOUS_LOCK}" "${DEPS_ROOT}/install.lock"
  fi
  die "installed rat reports an unexpected version: ${rat_version_output}"
fi

write_install_lock
rm -rf "${BACKUP_INSTALL}"
rm -f "${PREVIOUS_LOCK}"

echo "Installed RAT-PAC at ${INSTALL_DIR}"
echo "Run the simulation with: ${SCRIPT_DIR}/run.sh"
