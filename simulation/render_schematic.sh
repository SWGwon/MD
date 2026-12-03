#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEPS_DIR="$(realpath -m "${SCHEMATIC_DEPS_DIR:-${PROJECT_ROOT}/.deps/schematic}")"
VENV_PYTHON="${DEPS_DIR}/venv/bin/python"
PYTHON_BIN="${SCHEMATIC_PYTHON:-python3}"
NEEDS_PDF=1

for argument in "$@"; do
  case "${argument}" in
    -h|--help|--validate-only|--format=svg)
      NEEDS_PDF=0
      ;;
  esac
done
for ((index = 1; index <= $#; index++)); do
  if [[ "${!index}" == "--format" ]]; then
    next=$((index + 1))
    if ((next <= $#)) && [[ "${!next}" == "svg" ]]; then
      NEEDS_PDF=0
    fi
  fi
done

supports_pdf() {
  "$1" -c 'try:
 import cairo
except ImportError:
 import cairocffi' >/dev/null 2>&1
}

if ((NEEDS_PDF == 1)) && ! supports_pdf "${PYTHON_BIN}"; then
  if supports_pdf python3; then
    PYTHON_BIN="python3"
  elif [[ -x "${VENV_PYTHON}" ]] && supports_pdf "${VENV_PYTHON}"; then
    PYTHON_BIN="${VENV_PYTHON}"
  else
    "${SCRIPT_DIR}/setup_schematic.sh"
    if supports_pdf "${PYTHON_BIN}"; then
      :
    elif supports_pdf python3; then
      PYTHON_BIN="python3"
    elif [[ -x "${VENV_PYTHON}" ]] && supports_pdf "${VENV_PYTHON}"; then
      PYTHON_BIN="${VENV_PYTHON}"
    else
      echo "render_schematic: PDF backend setup did not produce a usable Python" >&2
      exit 1
    fi
  fi
fi

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/render_schematic.py" "$@"
