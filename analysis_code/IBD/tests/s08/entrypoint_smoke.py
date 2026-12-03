"""Launch the installed console script in another cwd and close its own XCB window."""

import json
import os
import subprocess
import time
from pathlib import Path


def main():
    root = Path("/home/sgwon/MD/analysis_code/IBD")
    env = dict(
        os.environ,
        QT_QPA_PLATFORM="xcb",
        LD_LIBRARY_PATH=str(root / "cache/S06/desktop-runtime/usr/lib/x86_64-linux-gnu"),
    )
    command = [
        str(root / ".venv-s08/bin/ibd-gui"),
        "--result",
        "/home/sgwon/MD/results/ibd/gui/S08/day4_export",
    ]
    evidence = {"command": command, "cwd": "/tmp", "platform": "xcb", "manual_input": False}
    log = (root / "docs/validation/S08_entrypoint_stderr.log").open("w")
    process = subprocess.Popen(command, cwd="/tmp", env=env, stdout=log, stderr=log)
    try:
        start = time.monotonic()
        window = None
        while time.monotonic() - start < 90:
            lines = subprocess.check_output(["wmctrl", "-lp"], text=True).splitlines()
            window = next(
                (line.split()[0] for line in lines if line.split()[2] == str(process.pid)), None
            )
            if window:
                evidence["window"] = next(line for line in lines if line.startswith(window))
                break
            if process.poll() is not None:
                raise AssertionError("entrypoint exited before showing a window")
            time.sleep(0.2)
        assert window, "no desktop window"
        # Let the real entrypoint finish reopening the result, then request ordinary window close.
        time.sleep(15)
        # Desktop replaces its initial window after loading; resolve the current own window.
        lines = subprocess.check_output(["wmctrl", "-lp"], text=True).splitlines()
        windows = [line.split()[0] for line in lines if line.split()[2] == str(process.pid)]
        assert windows
        evidence["closed_windows"] = windows
        for window in windows:
            subprocess.run(["wmctrl", "-ic", window], check=True)
        evidence["exit_code"] = process.wait(timeout=30)
        assert evidence["exit_code"] == 0
        evidence["status"] = "pass"
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=30)
        log.close()
        (root / "docs/validation/S08_entrypoint.json").write_text(json.dumps(evidence, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
