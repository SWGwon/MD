#!/usr/bin/env python3
"""Write a reproducibility manifest for a generic parallel RAT macro run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path


def command_output(*command: str) -> str | None:
    try:
        result = subprocess.run(
            command,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def first_line(value: str | None) -> str | None:
    lines = (value or "").splitlines()
    return lines[0] if lines else None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def display_path(path: Path, project_root: Path) -> str:
    resolved = path.resolve()
    root = project_root.resolve()
    try:
        return str(resolved.relative_to(root))
    except ValueError:
        return str(resolved)


def file_record(
    source: Path,
    project_root: Path,
    *,
    logical_path: Path | None = None,
) -> dict[str, object]:
    return {
        "path": display_path(logical_path or source, project_root),
        "bytes": source.stat().st_size,
        "sha256": sha256(source),
    }


def parse_versions(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value.strip().strip('"')
    return values


def geant4_nuclear_datasets() -> dict[str, str | None]:
    """Record the data directories that control radioactive decay output."""
    data_root_text = os.environ.get("GEANT4_DATA_DIR")
    data_root = Path(data_root_text) if data_root_text else None
    requested = {
        "radioactive_decay": ("G4RADIOACTIVEDATA", "RadioactiveDecay"),
        "photon_evaporation": ("G4LEVELGAMMADATA", "PhotonEvaporation"),
        "ensdf_state": ("G4ENSDFSTATEDATA", "G4ENSDFSTATE"),
    }
    datasets: dict[str, str | None] = {}
    for label, (environment_name, prefix) in requested.items():
        explicit = os.environ.get(environment_name)
        if explicit:
            candidate = Path(explicit)
            datasets[label] = candidate.name if candidate.is_dir() else None
            continue
        matches = (
            sorted(path for path in data_root.glob(f"{prefix}*") if path.is_dir())
            if data_root and data_root.is_dir()
            else []
        )
        datasets[label] = matches[-1].name if matches else None
    return datasets


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--output-path", required=True, type=Path)
    parser.add_argument("--validation", required=True, type=Path)
    parser.add_argument("--macro", required=True, type=Path)
    parser.add_argument("--macro-snapshot", required=True, type=Path)
    parser.add_argument("--input", action="append", default=[], type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--events", required=True, type=int)
    parser.add_argument("--jobs-requested", required=True, type=int)
    parser.add_argument("--jobs-used", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument(
        "--validation-mode", required=True, choices=("root", "outntuple")
    )
    parser.add_argument("--merge-method", required=True, choices=("copy", "hadd"))
    parser.add_argument("--merge-log", required=True, type=Path)
    parser.add_argument("--keep-parts", action="store_true")
    parser.add_argument("--started-at", required=True)
    parser.add_argument("--finished-at", required=True)
    parser.add_argument(
        "--worker",
        action="append",
        nargs=7,
        default=[],
        metavar=(
            "INDEX",
            "EVENTS",
            "SEED",
            "MACRO",
            "ROOT_SHARD",
            "STDOUT_LOG",
            "RAT_LOG",
        ),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    script_dir = Path(__file__).resolve().parent
    project_root = script_dir.parent
    versions = parse_versions(script_dir / "versions.env")
    deps_root = Path(
        os.environ.get("RATPAC_DEPS_DIR", project_root / ".deps" / "ratpac")
    )
    install_lock_path = deps_root / "install.lock"
    rat_executable = shutil.which("rat")

    workers: list[dict[str, object]] = []
    triggered_total = 0
    fatal_patterns: set[str] = set()
    fatal_re = re.compile(r"(segmentation fault|fatal exception|\bexception:)", re.I)
    triggered_re = re.compile(r"([0-9]+) triggered events")
    for fields in args.worker:
        (
            index_text,
            events_text,
            seed_text,
            macro_text,
            shard_text,
            stdout_text,
            rat_log_text,
        ) = fields
        macro_path = Path(macro_text)
        shard_path = Path(shard_text)
        stdout_path = Path(stdout_text)
        rat_log_path = Path(rat_log_text)
        stdout_contents = stdout_path.read_text(encoding="utf-8", errors="replace")
        rat_log_contents = rat_log_path.read_text(encoding="utf-8", errors="replace")
        triggered = sum(
            int(match.group(1)) for match in triggered_re.finditer(stdout_contents)
        )
        triggered_total += triggered
        for contents in (stdout_contents, rat_log_contents):
            fatal_patterns.update(match.group(0) for match in fatal_re.finditer(contents))
        workers.append(
            {
                "index": int(index_text),
                "events": int(events_text),
                "seed": int(seed_text),
                "beam_macro": file_record(macro_path, project_root),
                "root_shard": file_record(shard_path, project_root),
                "root_shard_retained": args.keep_parts,
                "stdout_log": file_record(stdout_path, project_root),
                "rat_log": file_record(rat_log_path, project_root),
                "triggered_events_reported": triggered,
            }
        )

    validation = json.loads(args.validation.read_text(encoding="utf-8"))
    if validation.get("mode") != args.validation_mode:
        raise ValueError("validation result mode differs from the requested mode")
    if validation.get("ok") is not True:
        raise ValueError("cannot publish a manifest for failed validation")

    chain_names = (
        "versions.env",
        "env.sh",
        "run.sh",
        "validate_output.C",
        "write_manifest.py",
    )
    chain = [
        file_record(script_dir / name, project_root)
        for name in chain_names
        if (script_dir / name).is_file()
    ]
    patch_path = script_dir / "patches" / "ratpac-2.1.3-modern-stack.patch"
    inputs: dict[str, object] = {
        "user_macro": file_record(args.macro, project_root),
        "macro_snapshot": file_record(args.macro_snapshot, project_root),
        "declared": [file_record(path, project_root) for path in args.input],
        "chain": chain,
    }
    if patch_path.is_file():
        inputs["compatibility_patch"] = file_record(patch_path, project_root)

    git_head = command_output("git", "-C", str(project_root), "rev-parse", "HEAD")
    git_status = command_output("git", "-C", str(project_root), "status", "--porcelain")
    manifest = {
        "schema_version": 2,
        "mode": "rat_macro_parallel",
        "mode_note": (
            "The user macro owns geometry, generator, physics, and output schema. "
            "The runner only assigns seeds, appends worker beamOn commands, merges "
            "ROOT shards, and applies the selected structural validation."
        ),
        "timing": {"started_at": args.started_at, "finished_at": args.finished_at},
        "request": {
            "events": args.events,
            "jobs_requested": args.jobs_requested,
            "jobs_used": args.jobs_used,
            "base_seed": args.seed,
            "validation_mode": args.validation_mode,
            "workdir": display_path(args.workdir, project_root),
        },
        "workers": workers,
        "merge": {
            "method": args.merge_method,
            "log": file_record(args.merge_log, project_root),
        },
        "software": {
            "ratpac_repository": versions.get("RATPAC_REPOSITORY"),
            "ratpac_ref": versions.get("RATPAC_REF"),
            "ratpac_expected_version": versions.get("RATPAC_EXPECTED_VERSION"),
            "ratpac_setup_ref": versions.get("RATPAC_SETUP_REF"),
            "rat_version": first_line(command_output("rat", "--version")),
            "root_version": command_output("root-config", "--version"),
            "geant4_version": command_output("geant4-config", "--version"),
            "geant4_nuclear_datasets": geant4_nuclear_datasets(),
            "cmake_version": first_line(command_output("cmake", "--version")),
            "compiler_version": first_line(command_output("c++", "--version")),
            "python_version": platform.python_version(),
            "install_lock": parse_versions(install_lock_path),
            "rat_executable": file_record(Path(rat_executable), project_root)
            if rat_executable
            else None,
            "host": platform.platform(),
        },
        "repository": {"head": git_head, "dirty": bool(git_status)},
        "inputs": inputs,
        "validation": validation,
        "diagnostics": {
            "triggered_events_reported": triggered_total,
            "fatal_log_patterns": sorted(fatal_patterns),
        },
        "assets": {
            "output": file_record(
                args.output, project_root, logical_path=args.output_path
            )
        },
    }
    args.manifest.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
