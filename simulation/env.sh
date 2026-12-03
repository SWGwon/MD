#!/usr/bin/env bash
# Source this file to load the project-local RAT-PAC environment.

_md_sim_script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_md_sim_project_root="$(cd "${_md_sim_script_dir}/.." && pwd)"
_md_sim_deps_root="${RATPAC_DEPS_DIR:-${_md_sim_project_root}/.deps/ratpac}"

_md_sim_source_relaxed() {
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

# ratpac-setup's env.sh loads its project-local ROOT and Geant4 stack.
if [[ -f "${_md_sim_deps_root}/stack/env.sh" ]]; then
  _md_sim_source_relaxed "${_md_sim_deps_root}/stack/env.sh"
elif [[ -n "${GEANT4_ENV:-}" && -f "${GEANT4_ENV}" ]]; then
  _md_sim_source_relaxed "${GEANT4_ENV}"
elif [[ -f /usr/local/bin/geant4.sh ]]; then
  _md_sim_source_relaxed /usr/local/bin/geant4.sh
fi

_md_sim_prefix="${_md_sim_deps_root}/install"
_md_sim_lock="${_md_sim_deps_root}/install.lock"
_md_sim_versions="${_md_sim_script_dir}/versions.env"
_md_sim_patch="${_md_sim_script_dir}/patches/ratpac-2.1.3-modern-stack.patch"
_md_sim_ref="$(awk -F= '$1 == "RATPAC_REF" {gsub(/[\"]/, "", $2); print $2}' "${_md_sim_versions}")"
_md_sim_version="$(awk -F= '$1 == "RATPAC_EXPECTED_VERSION" {gsub(/[\"]/, "", $2); print $2}' "${_md_sim_versions}")"
_md_sim_patch_sha="$(sha256sum "${_md_sim_patch}" | awk '{print $1}')"
_md_sim_error=""

if [[ ! -f "${_md_sim_prefix}/bin/ratpac.sh" || ! -f "${_md_sim_lock}" ]]; then
  _md_sim_error="the project-local RAT-PAC installation is missing"
elif ! command -v root-config >/dev/null 2>&1 || \
     ! command -v geant4-config >/dev/null 2>&1 || \
     ! command -v cmake >/dev/null 2>&1 || ! command -v c++ >/dev/null 2>&1; then
  _md_sim_error="the locked build/runtime toolchain is unavailable"
elif ! grep -Fxq "ratpac_ref=${_md_sim_ref}" "${_md_sim_lock}" || \
     ! grep -Fxq "ratpac_version=${_md_sim_version}" "${_md_sim_lock}" || \
     ! grep -Fxq "root_version=$(root-config --version)" "${_md_sim_lock}" || \
     ! grep -Fxq "geant4_version=$(geant4-config --version)" "${_md_sim_lock}" || \
     ! grep -Fxq "cmake_version=$(cmake --version | awk 'NR == 1 {print $3}')" \
       "${_md_sim_lock}" || \
     ! grep -Fxq "compiler_version=$(c++ -dumpfullversion -dumpversion)" \
       "${_md_sim_lock}" || \
     ! grep -Fxq "patch_sha256=${_md_sim_patch_sha}" "${_md_sim_lock}"; then
  _md_sim_error="the project-local RAT-PAC installation does not match its lock"
else
  _md_sim_source_relaxed "${_md_sim_prefix}/bin/ratpac.sh"
  if ! rat --version 2>&1 | grep -Fq "version ${_md_sim_version}"; then
    _md_sim_error="the project-local RAT executable reports an unexpected version"
  elif ! geant4-config --check-datasets >/dev/null 2>&1; then
    _md_sim_error="one or more required Geant4 datasets are unavailable"
  fi
fi

if [[ -n "${_md_sim_error}" ]]; then
  echo "RAT-PAC is not ready: ${_md_sim_error}. Run ${_md_sim_script_dir}/setup.sh." >&2
  unset -f _md_sim_source_relaxed
  unset _md_sim_script_dir _md_sim_project_root _md_sim_deps_root _md_sim_prefix
  unset _md_sim_lock _md_sim_versions _md_sim_patch _md_sim_ref _md_sim_version
  unset _md_sim_patch_sha _md_sim_error
  return 1 2>/dev/null || exit 1
fi

export MD_RATPAC_PREFIX="${_md_sim_prefix}"
export MD_RATPAC_PROJECT_ROOT="${_md_sim_project_root}"
unset -f _md_sim_source_relaxed
unset _md_sim_script_dir _md_sim_project_root _md_sim_deps_root _md_sim_prefix
unset _md_sim_lock _md_sim_versions _md_sim_patch _md_sim_ref _md_sim_version
unset _md_sim_patch_sha _md_sim_error
