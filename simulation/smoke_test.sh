#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/md-ratpac-smoke.XXXXXX")"
cleanup() {
  status=$?
  trap - EXIT
  if ((status == 0)); then
    rm -rf "${TEMP_DIR}"
  else
    echo "Smoke-test artifacts preserved at ${TEMP_DIR}" >&2
  fi
  exit "${status}"
}
trap cleanup EXIT

"${SCRIPT_DIR}/run_gui.sh" --self-test
"${SCRIPT_DIR}/view_geometry.sh" --help >/dev/null

"${SCRIPT_DIR}/check_geometry.sh"

"${SCRIPT_DIR}/run.sh" \
  --macro "${SCRIPT_DIR}/macros/examples/gamma_662kev.mac" \
  --events 3 \
  --jobs 2 \
  --seed 424242 \
  --validation outntuple \
  --input "${SCRIPT_DIR}/macros/md_detector.mac" \
  --input "${SCRIPT_DIR}/ratdb/MD" \
  --output "${TEMP_DIR}/smoke.root"

test -s "${TEMP_DIR}/smoke.root"
test -s "${TEMP_DIR}/smoke.validation.json"
test -s "${TEMP_DIR}/smoke.manifest.json"
test ! -e "${TEMP_DIR}/smoke.workers/worker_0.root"
test ! -e "${TEMP_DIR}/smoke.workers/worker_1.root"

python3 - "${TEMP_DIR}/smoke.manifest.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    manifest = json.load(stream)

assert manifest["schema_version"] == 2
assert manifest["mode"] == "rat_macro_parallel"
assert manifest["request"]["events"] == 3
assert manifest["request"]["jobs_requested"] == 2
assert manifest["request"]["jobs_used"] == 2
assert manifest["request"]["validation_mode"] == "outntuple"
assert [worker["events"] for worker in manifest["workers"]] == [2, 1]
assert [worker["seed"] for worker in manifest["workers"]] == [424242, 424243]
assert manifest["validation"]["ok"] is True
assert manifest["validation"]["mode"] == "outntuple"
assert manifest["validation"]["meta_entries"] == 2
assert manifest["validation"]["processed_ds_events"] == 3
assert set(manifest["assets"]) == {"output"}
PY

# A user macro with its own beamOn would defeat exact event splitting. Reuse a
# generated worker epilogue to verify that such input is rejected preflight.
if "${SCRIPT_DIR}/run.sh" \
  --macro "${TEMP_DIR}/smoke.workers/worker_0.mac" \
  --events 1 --no-auto-setup \
  > "${TEMP_DIR}/beamon-rejection.log" 2>&1; then
  echo "run.sh accepted a macro containing /run/beamOn" >&2
  exit 1
fi
grep -Fq "active /run/beamOn found" "${TEMP_DIR}/beamon-rejection.log"

echo "RAT-PAC smoke test passed."
