#!/usr/bin/env bash
# Open the data-selection GUI without activating a venv or setting Qt paths.
set -euo pipefail

ibd_project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ibd_gui="$ibd_project_dir/.venv-s08/bin/ibd-gui"
ibd_qt_libs="$ibd_project_dir/cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu"

if [[ ! -x "$ibd_gui" ]]; then
    printf 'GUI 실행 환경이 없습니다. 설치 안내: %s/docs/INSTALL_KO.md\n' "$ibd_project_dir" >&2
    exit 1
fi

if [[ -d "$ibd_qt_libs" ]]; then
    export LD_LIBRARY_PATH="$ibd_qt_libs${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

if [[ $# -gt 0 && "$1" != -* ]]; then
    ibd_input="$1"
    shift
    if [[ -f "$ibd_input/job.json" && -f "$ibd_input/result.json" ]]; then
        set -- --result "$ibd_input" "$@"
    else
        set -- --data "$ibd_input" "$@"
    fi
fi

exec "$ibd_gui" "$@"
