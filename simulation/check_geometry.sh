#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/md-ratpac-geometry.XXXXXX")"

cleanup() {
  status=$?
  trap - EXIT
  if ((status == 0)); then
    rm -rf "${TEMP_DIR}"
  else
    echo "Geometry-check artifacts preserved at ${TEMP_DIR}" >&2
  fi
  exit "${status}"
}
trap cleanup EXIT

"${SCRIPT_DIR}/setup.sh"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/env.sh"

STDOUT_LOG="${TEMP_DIR}/geometry.stdout.log"
RAT_LOG="${TEMP_DIR}/geometry.rat.log"

(
  cd "${PROJECT_ROOT}"
  rat -s 170143 \
    -o "${TEMP_DIR}/geometry.root" \
    -l "${RAT_LOG}" \
    "${SCRIPT_DIR}/macros/md_detector.mac" \
    "${SCRIPT_DIR}/macros/check_geometry.mac" \
    > "${STDOUT_LOG}" 2>&1
)

grep -Fq "Geometry overlaps check completed !" "${STDOUT_LOG}" \
  || { echo "Geometry overlap check did not complete" >&2; exit 1; }

if grep -Eq "GeomVol1002|Overlap with (mother volume|volume already placed)" \
    "${STDOUT_LOG}" "${RAT_LOG}"; then
  echo "Geometry overlap detected; inspect ${TEMP_DIR}" >&2
  exit 1
fi

echo "MD geometry overlap check passed (100000 points/volume, 0.001 mm tolerance)."
