#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEPS_DIR="$(realpath -m "${SCHEMATIC_DEPS_DIR:-${PROJECT_ROOT}/.deps/schematic}")"
VENV_DIR="${DEPS_DIR}/venv"
MARKER="${DEPS_DIR}/.md-schematic-deps"
FORCE=0

usage() {
  cat <<'EOF'
Usage: simulation/setup_schematic.sh [--force]

Prepare the small PDF backend used by render_schematic.sh. System PyCairo is
reused when available. Otherwise a project-local cairocffi environment is
created under .deps/schematic.

Options:
      --force  Recreate the project-local environment
  -h, --help   Show this help

Environment:
  SCHEMATIC_DEPS_DIR  Override the project-local dependency directory
EOF
}

die() {
  echo "setup_schematic: $*" >&2
  exit 1
}

supports_pdf() {
  "$1" -c 'try:
 import cairo
except ImportError:
 import cairocffi' >/dev/null 2>&1
}

while (($#)); do
  case "$1" in
    --force)
      FORCE=1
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

command -v python3 >/dev/null 2>&1 || die "Python 3 is required"
command -v realpath >/dev/null 2>&1 || die "realpath (coreutils) is required"
command -v flock >/dev/null 2>&1 || die "flock (util-linux) is required"

if ((FORCE == 0)) && supports_pdf python3; then
  echo "Schematic PDF backend is available from system Python."
  exit 0
fi

case "${DEPS_DIR}" in
  /|"${PROJECT_ROOT}"|"${SCRIPT_DIR}")
    die "unsafe SCHEMATIC_DEPS_DIR: ${DEPS_DIR}"
    ;;
esac
if [[ -e "${DEPS_DIR}" && ! -d "${DEPS_DIR}" ]]; then
  die "dependency path is not a directory: ${DEPS_DIR}"
fi
mkdir -p "${DEPS_DIR}"
if [[ ! -f "${MARKER}" ]]; then
  if [[ -n "$(find "${DEPS_DIR}" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
    die "refusing to use non-empty unrecognized dependency directory: ${DEPS_DIR}"
  fi
  printf 'created by simulation/setup_schematic.sh\n' > "${MARKER}"
fi
exec {LOCK_FD}>"${DEPS_DIR}/setup.lock"
flock "${LOCK_FD}"

if ((FORCE == 1)) && [[ -d "${VENV_DIR}" ]]; then
  find "${VENV_DIR}" -depth -delete
fi
if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
  python3 -m venv "${VENV_DIR}" \
    || die "python3-venv is required to create ${VENV_DIR}"
fi
"${VENV_DIR}/bin/python" -m pip install \
  --disable-pip-version-check \
  --no-input \
  --requirement "${SCRIPT_DIR}/schematic_requirements.txt"
supports_pdf "${VENV_DIR}/bin/python" \
  || die "cairocffi installed, but libcairo could not be loaded"
echo "Schematic PDF backend is ready at ${VENV_DIR}."
