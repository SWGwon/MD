"""S04 real sensitivity checks, reusing baseline S04 records for time-block scans."""

import subprocess
from pathlib import Path

BASE = Path("/home/sgwon/MD/results/ibd/gui/S04")
PYTHON = str(Path.cwd() / ".venv/bin/python")


def main():
    for threshold in (20, 40, 60):
        command = [
            PYTHON,
            "tests/s04/run_day4.py",
            "--parts",
            "1",
            "29",
            "58",
            "--ch2",
            str(threshold),
            "--output",
            str(BASE / f"ch2_{threshold}_parts01_29_58"),
        ]
        with (BASE / f"scan_ch2_{threshold}_run2.log").open("x") as log:
            subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
        print("completed", command, flush=True)
    command = [
        PYTHON,
        "tests/s04/run_day4.py",
        "--parts",
        "1",
        "29",
        "58",
        "--allow-main-rail",
        "--output",
        str(BASE / "allow_main_rail_parts01_29_58"),
    ]
    with (BASE / "scan_main_rail.log").open("x") as log:
        subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
    print("completed", command, flush=True)
    for block in (30, 120):
        command = [
            PYTHON,
            "tests/s04/run_day4.py",
            "--parts",
            "1",
            "29",
            "58",
            "--reuse-records-from",
            str(BASE / "day4_all"),
            "--block-seconds",
            str(block),
            "--output",
            str(BASE / f"block{block}_parts01_29_58"),
        ]
        with (BASE / f"scan_block{block}.log").open("x") as log:
            subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
        print("completed", command, flush=True)


if __name__ == "__main__":
    main()
