#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STUDY_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

python3 -m py_compile "${STUDY_DIR}/analyze_position_resolution.py"
python3 "${STUDY_DIR}/analyze_position_resolution.py" --self-test

python3 - "${STUDY_DIR}" <<'PY'
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, sys.argv[1])
import analyze_position_resolution as position

try:
    position.command_run(SimpleNamespace(bootstrap_replicates=499))
except position.PositionStudyError as error:
    if "at least 500 bootstrap" not in str(error):
        raise
else:
    raise SystemExit("499-replicate production gate unexpectedly passed")
PY

echo "position-resolution smoke PASS"
