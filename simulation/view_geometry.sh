#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
AUTO_SETUP=1

usage() {
  cat <<'EOF'
Usage: simulation/view_geometry.sh [--no-auto-setup]

Open the simplified MD detector in RAT-PAC's interactive OpenGL/Qt viewer.

Options:
      --no-auto-setup  Fail if RAT-PAC is not already installed
  -h, --help           Show this help
EOF
}

die() {
  echo "view_geometry: $*" >&2
  exit 1
}

while (($#)); do
  case "$1" in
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

VIEW_MACRO="${SCRIPT_DIR}/macros/view_geometry.mac"
[[ -r "${VIEW_MACRO}" ]] || die "view macro is missing: ${VIEW_MACRO}"
command -v realpath >/dev/null 2>&1 || die "realpath (coreutils) is required"
command -v flock >/dev/null 2>&1 || die "flock (util-linux) is required"

if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
  die "a graphical desktop, DISPLAY, or WAYLAND_DISPLAY is required"
fi

# Avoid taking setup.sh's exclusive lock when the locked installation is
# already usable. This lets the viewer start while a simulation holds the
# dependency lock in shared mode.
if ! (source "${SCRIPT_DIR}/env.sh" >/dev/null 2>&1); then
  if ((AUTO_SETUP == 0)); then
    die "RAT-PAC is not ready; run simulation/setup.sh"
  fi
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

cd "${PROJECT_ROOT}"
exec rat -g "${VIEW_MACRO}"
