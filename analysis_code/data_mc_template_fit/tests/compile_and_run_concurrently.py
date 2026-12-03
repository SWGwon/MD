#!/usr/bin/env python3
"""Compile through the production helper, then keep the published binary busy."""

from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runner", required=True, type=Path)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--running-marker", type=Path)
    args = parser.parse_args()

    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("template_fit_runner", args.runner)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import {args.runner}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.compile_fitter(args.binary)

    args.output.mkdir(parents=True, exist_ok=True)
    command = [
        str(args.binary),
        "--grid", str(args.inputs / "grid.tsv"),
        "--data-minus", str(args.inputs / "data_m400.root"),
        "--data-center", str(args.inputs / "data_0.root"),
        "--data-plus", str(args.inputs / "data_p400.root"),
        "--background", str(args.inputs / "background.root"),
        "--output", str(args.output),
        "--direct-nodes-only",
        "--coarse-resolution-step", "0.20",
        "--fine-resolution-step", "0.02",
    ]
    process = subprocess.Popen(command)
    if args.running_marker is not None:
        args.running_marker.write_text(f"{process.pid}\n", encoding="utf-8")
    return process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
