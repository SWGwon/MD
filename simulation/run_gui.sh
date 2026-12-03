#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_CMD="${PYTHON:-python3}"

command -v "${PYTHON_CMD}" >/dev/null 2>&1 \
  || { echo "simulation GUI: Python 3.10+ is required" >&2; exit 1; }
"${PYTHON_CMD}" -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' \
  || { echo "simulation GUI: Python 3.10+ is required" >&2; exit 1; }

if [[ "${1:-}" != "--self-test" ]]; then
  if ! "${PYTHON_CMD}" - <<'PY'
try:
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    root.update_idletasks()
    root.destroy()
except Exception:
    raise SystemExit(1)
PY
  then
    cat >&2 <<'EOF'
simulation GUI: Tk desktop를 열 수 없습니다.
graphical desktop/X11 연결과 python3-tk가 필요합니다.
Ubuntu/Debian에서는 `sudo apt install python3-tk`로 설치할 수 있습니다.
EOF
    exit 1
  fi
fi

exec "${PYTHON_CMD}" "${SCRIPT_DIR}/run_gui.py" "$@"
