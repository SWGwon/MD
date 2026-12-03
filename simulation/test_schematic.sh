#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEPS_DIR="$(realpath -m "${SCHEMATIC_DEPS_DIR:-${PROJECT_ROOT}/.deps/schematic}")"
PYTHON_BIN="${SCHEMATIC_PYTHON:-python3}"

supports_pdf() {
  "$1" -c 'try:
 import cairo
except ImportError:
 import cairocffi' >/dev/null 2>&1
}

if ! supports_pdf "${PYTHON_BIN}"; then
  "${SCRIPT_DIR}/setup_schematic.sh"
  PYTHON_BIN="${DEPS_DIR}/venv/bin/python"
fi

cd "${PROJECT_ROOT}"
"${PYTHON_BIN}" -m unittest discover \
  -s "${SCRIPT_DIR}/tests" \
  -p 'test_render_schematic.py' \
  -v
