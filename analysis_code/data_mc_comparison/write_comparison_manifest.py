#!/usr/bin/env python3
"""Write a deterministic provenance manifest for the optical-gel data/MC comparison."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import subprocess
from typing import Any


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def repo_path(path: pathlib.Path, repo: pathlib.Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def file_record(path: pathlib.Path, repo: pathlib.Path) -> dict[str, Any]:
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(resolved)
    return {
        "path": repo_path(resolved, repo),
        "bytes": resolved.stat().st_size,
        "sha256": sha256(resolved),
    }


def run_text(*command: str, cwd: pathlib.Path) -> str:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def compact_mc_manifest(path: pathlib.Path, repo: pathlib.Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    return {
        "file": file_record(path, repo),
        "request": payload.get("request"),
        "repository": payload.get("repository"),
        "timing": payload.get("timing"),
        "validation": payload.get("validation"),
        "output_asset": payload.get("assets", {}).get("output"),
        "inputs": payload.get("inputs"),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, type=pathlib.Path)
    parser.add_argument("--output-dir", required=True, type=pathlib.Path)
    parser.add_argument("--manifest", required=True, type=pathlib.Path)
    parser.add_argument("--macro", required=True, type=pathlib.Path)
    parser.add_argument("--wrapper", required=True, type=pathlib.Path)
    parser.add_argument("--helper", required=True, type=pathlib.Path)
    parser.add_argument("--cs-data", required=True, type=pathlib.Path)
    parser.add_argument("--co-data", required=True, type=pathlib.Path)
    parser.add_argument("--background-data", required=True, type=pathlib.Path)
    parser.add_argument("--cs-underfill-mc", required=True, type=pathlib.Path)
    parser.add_argument("--co-underfill-mc", required=True, type=pathlib.Path)
    parser.add_argument("--cs-full-fill-mc", required=True, type=pathlib.Path)
    parser.add_argument("--co-full-fill-mc", required=True, type=pathlib.Path)
    parser.add_argument("--cs-underfill-manifest", required=True, type=pathlib.Path)
    parser.add_argument("--co-underfill-manifest", required=True, type=pathlib.Path)
    parser.add_argument("--cs-full-fill-manifest", required=True, type=pathlib.Path)
    parser.add_argument("--co-full-fill-manifest", required=True, type=pathlib.Path)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    repo = args.repo.resolve()
    out_dir = args.output_dir.resolve()
    metrics_path = out_dir / "metrics.json"
    with metrics_path.open(encoding="utf-8") as handle:
        metrics = json.load(handle)

    inputs = {
        "data_cs137": file_record(args.cs_data, repo),
        "data_co60": file_record(args.co_data, repo),
        "data_background": file_record(args.background_data, repo),
        "mc_cs137_underfill_2L_primary": file_record(args.cs_underfill_mc, repo),
        "mc_co60_underfill_2L_primary": file_record(args.co_underfill_mc, repo),
        "mc_cs137_full_fill_systematic": file_record(args.cs_full_fill_mc, repo),
        "mc_co60_full_fill_systematic": file_record(args.co_full_fill_mc, repo),
    }
    mc_manifests = {
        "cs137_underfill_2L_primary": compact_mc_manifest(args.cs_underfill_manifest, repo),
        "co60_underfill_2L_primary": compact_mc_manifest(args.co_underfill_manifest, repo),
        "cs137_full_fill_systematic": compact_mc_manifest(args.cs_full_fill_manifest, repo),
        "co60_full_fill_systematic": compact_mc_manifest(args.co_full_fill_manifest, repo),
    }

    output_records: dict[str, Any] = {}
    manifest_resolved = args.manifest.resolve()
    for path in sorted(out_dir.iterdir()):
        if path.is_file() and path.resolve() != manifest_resolved:
            output_records[path.name] = file_record(path, repo)

    git_head = run_text("git", "rev-parse", "HEAD", cwd=repo)
    git_status = run_text("git", "status", "--short", cwd=repo)
    root_version = run_text("root-config", "--version", cwd=repo)
    sources = {
        "root_macro": file_record(args.macro, repo),
        "runner": file_record(args.wrapper, repo),
        "manifest_writer": file_record(args.helper, repo),
    }

    source_metrics = metrics["sources"]
    manifest = {
        "schema_version": 1,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
        "repository": {
            "path": str(repo),
            "git_head": git_head or None,
            "dirty": bool(git_status),
        },
        "software": {
            "root_version": root_version or None,
            "python_version": run_text("python3", "--version", cwd=repo) or None,
        },
        "analysis_sources": sources,
        "inputs": inputs,
        "mc_manifests": mc_manifests,
        "configuration": {
            "nominal_npe_per_charge_unit": metrics["analysis"]["nominal_npe_per_charge_unit"],
            "measurement_target_gain": metrics["analysis"]["measurement_target_gain"],
            "measurement_target_gain_status": metrics["analysis"]["measurement_target_gain_status"],
            "hardware_trigger_threshold_mV": metrics["analysis"]["hardware_trigger_threshold_mV"],
            "hardware_trigger_logic": metrics["analysis"]["hardware_trigger_logic"],
            "hardware_trigger_forward_model_applied": metrics["analysis"]["hardware_trigger_forward_model_applied"],
            "ttt_clock_hz": metrics["analysis"]["ttt_clock_hz"],
            "primary_fill_assumption": "exact 2 L underfill",
            "systematic_fill_alternative": "full fill",
            "measured_fill_state_encoded_in_root_files": False,
            "comparison_normalization": "independent unit-area shapes; no absolute-rate claim",
        },
        "exact_ttt_spans": {
            "cs137": source_metrics["Cs137"]["data"]["ttt"],
            "co60": source_metrics["Co60"]["data"]["ttt"],
            "background": source_metrics["Cs137"]["data"]["background_ttt"],
        },
        "diagnostic_snapshot": metrics["common_response_scale_diagnostic"],
        "trigger_sensitivity_snapshot": metrics["provisional_trigger_sensitivity_audit"],
        "outputs": output_records,
    }

    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.manifest.with_suffix(args.manifest.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, args.manifest)


if __name__ == "__main__":
    main()
