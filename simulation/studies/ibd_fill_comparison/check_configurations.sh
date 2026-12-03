#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIMULATION_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
PROJECT_ROOT="$(cd "${SIMULATION_DIR}/.." && pwd)"
TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/md-ibd-fill-geometry.XXXXXX")"

cleanup() {
  status=$?
  trap - EXIT
  if ((status == 0)); then
    rm -rf "${TEMP_DIR}"
  else
    echo "Configuration-check artifacts preserved at ${TEMP_DIR}" >&2
  fi
  exit "${status}"
}
trap cleanup EXIT

"${SIMULATION_DIR}/setup.sh"
# shellcheck disable=SC1091
source "${SIMULATION_DIR}/env.sh"

python3 "${SCRIPT_DIR}/validate_fill_geometry.py"

for configuration in full underfill_2L; do
  init_macro="${SCRIPT_DIR}/initialize_${configuration}.mac"
  stdout_log="${TEMP_DIR}/${configuration}.stdout.log"
  rat_log="${TEMP_DIR}/${configuration}.rat.log"

  (
    cd "${PROJECT_ROOT}"
    rat -v -s 170143 \
      -o "${TEMP_DIR}/${configuration}.root" \
      -l "${rat_log}" \
      "${init_macro}" \
      "${SIMULATION_DIR}/macros/check_geometry.mac" \
      > "${stdout_log}" 2>&1
  )

  grep -Fq "Geometry overlaps check completed !" "${stdout_log}" \
    || { echo "${configuration}: overlap check did not complete" >&2; exit 1; }
  if grep -Eq "GeomVol1002|Overlap with (mother volume|volume already placed)" \
      "${stdout_log}" "${rat_log}"; then
    echo "${configuration}: geometry overlap detected" >&2
    exit 1
  fi
  if grep -Eq "RINDEX.*(missing|not found)|No RINDEX" "${stdout_log}" "${rat_log}"; then
    echo "${configuration}: optical material is missing RINDEX" >&2
    exit 1
  fi
  grep -Fq "Loading optics: h6527_case_absorber_provisional" "${stdout_log}" \
    || { echo "${configuration}: H6527 case optical surface was not loaded" >&2; exit 1; }
  for assembly_volume in \
      h6527_magnetic_shield_case_0 \
      h6527_magnetic_shield_case_1 \
      h6527_socket_housing_0 \
      h6527_socket_housing_1; do
    grep -Eq "Checking overlaps for volume ${assembly_volume}:[01].*OK!" "${stdout_log}" \
      || { echo "${configuration}: missing/unchecked H6527 volume ${assembly_volume}" >&2; exit 1; }
  done

  for border in \
      ptfe_target_to_vessel \
      ptfe_end_plus_to_vessel \
      ptfe_end_minus_to_vessel; do
    grep -Fq "GeoSurfaceFactory: Constructing border ${border}" "${stdout_log}" \
      || { echo "${configuration}: missing PTFE border ${border}" >&2; exit 1; }
  done

  if [[ "${configuration}" == "underfill_2L" ]]; then
    grep -Fq "GeoSolidFactory: Constructing volume air_headspace_underfill_2L" "${stdout_log}" \
      || { echo "${configuration}: explicit air headspace was not constructed" >&2; exit 1; }
    grep -Fq \
      "GeoSurfaceFactory: Constructing border ptfe_headspace_to_vessel" \
      "${stdout_log}" \
      || { echo "${configuration}: missing dry-wall PTFE border" >&2; exit 1; }
  elif grep -Fq \
      "GeoSurfaceFactory: Constructing border ptfe_headspace_to_vessel" \
      "${stdout_log}"; then
    echo "${configuration}: disabled headspace PTFE border was constructed" >&2
    exit 1
  fi
done

echo "Full-fill and exact 2 L-underfill geometries passed dimensional, H6527-assembly, overlap, and PTFE-border checks."
