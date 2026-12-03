#!/usr/bin/env python3
"""Validate and aggregate the provenance of an IBD fill comparison."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ROLE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ALLOWED_INPUT_DIFFERENCES = ("macro_snapshot", "user_macro")


class ManifestError(ValueError):
    """Raised when the two runs cannot form a trustworthy comparison."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ManifestError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def display_path(path: Path, project_root: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(project_root.resolve()))
    except ValueError:
        return str(resolved)


def file_record(path: Path, project_root: Path) -> dict[str, object]:
    require(path.is_file(), f"required file does not exist: {path}")
    return {
        "path": display_path(path, project_root),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def load_json(path: Path, label: str) -> dict[str, Any]:
    require(path.is_file(), f"{label} does not exist: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ManifestError(f"cannot read {label}: {error}") from error
    require(isinstance(value, dict), f"{label} must contain a JSON object")
    return value


def mapping_at(value: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    result = value.get(key)
    require(isinstance(result, dict), f"{label}.{key} must be an object")
    return result


def valid_file_record(value: Any, label: str) -> dict[str, Any]:
    require(isinstance(value, dict), f"{label} must be a file record")
    require(isinstance(value.get("path"), str), f"{label}.path must be a string")
    size = value.get("bytes")
    require(isinstance(size, int) and size >= 0, f"{label}.bytes is invalid")
    digest = value.get("sha256")
    require(
        isinstance(digest, str) and SHA256_RE.fullmatch(digest) is not None,
        f"{label}.sha256 is invalid",
    )
    return value


def indexed_records(value: Any, label: str) -> dict[str, dict[str, Any]]:
    require(isinstance(value, list), f"{label} must be an array")
    indexed: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(value):
        record = valid_file_record(item, f"{label}[{index}]")
        path = record["path"]
        require(path not in indexed, f"duplicate path in {label}: {path}")
        indexed[path] = record
    return indexed


def sorted_records(records: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [records[path] for path in sorted(records)]


def validate_run(
    label: str, manifest: dict[str, Any], root_path: Path, project_root: Path
) -> dict[str, Any]:
    require(manifest.get("schema_version") == 2, f"{label}: unsupported run schema")
    require(manifest.get("mode") == "rat_macro_parallel", f"{label}: wrong mode")

    request = mapping_at(manifest, "request", label)
    events = request.get("events")
    jobs_used = request.get("jobs_used")
    base_seed = request.get("base_seed")
    require(isinstance(events, int) and events > 0, f"{label}: invalid event count")
    require(isinstance(jobs_used, int) and jobs_used > 0, f"{label}: invalid jobs_used")
    require(isinstance(base_seed, int) and base_seed > 0, f"{label}: invalid seed")

    workers = manifest.get("workers")
    require(isinstance(workers, list), f"{label}.workers must be an array")
    require(len(workers) == jobs_used, f"{label}: worker count differs from jobs_used")
    seen_indices: set[int] = set()
    worker_events = 0
    worker_seeds: list[int] = []
    for worker in workers:
        require(isinstance(worker, dict), f"{label}: invalid worker record")
        index = worker.get("index")
        count = worker.get("events")
        seed = worker.get("seed")
        require(isinstance(index, int), f"{label}: invalid worker index")
        require(index not in seen_indices, f"{label}: duplicate worker index {index}")
        require(isinstance(count, int) and count > 0, f"{label}: invalid worker events")
        require(isinstance(seed, int) and seed > 0, f"{label}: invalid worker seed")
        seen_indices.add(index)
        worker_events += count
        worker_seeds.append(seed)
    require(seen_indices == set(range(jobs_used)), f"{label}: worker indices are not dense")
    require(worker_events == events, f"{label}: worker events do not sum to request")
    require(
        sorted(worker_seeds) == list(range(base_seed, base_seed + jobs_used)),
        f"{label}: worker seeds are not the declared contiguous range",
    )

    validation = mapping_at(manifest, "validation", label)
    require(validation.get("ok") is True, f"{label}: run validation did not pass")
    require(
        validation.get("expected_ds_events") == events
        and validation.get("processed_ds_events") == events
        and validation.get("output_entries") == events,
        f"{label}: validated ROOT entry counts differ from requested events",
    )

    inputs = mapping_at(manifest, "inputs", label)
    user_macro = valid_file_record(inputs.get("user_macro"), f"{label}.inputs.user_macro")
    snapshot = valid_file_record(
        inputs.get("macro_snapshot"), f"{label}.inputs.macro_snapshot"
    )
    require(
        (user_macro["bytes"], user_macro["sha256"])
        == (snapshot["bytes"], snapshot["sha256"]),
        f"{label}: worker macro snapshot differs from the user macro",
    )

    assets = mapping_at(manifest, "assets", label)
    embedded_root = valid_file_record(assets.get("output"), f"{label}.assets.output")
    actual_root = file_record(root_path, project_root)
    require(
        (embedded_root["bytes"], embedded_root["sha256"])
        == (actual_root["bytes"], actual_root["sha256"]),
        f"{label}: current ROOT file differs from its run manifest",
    )

    return {
        "events": events,
        "jobs_requested": request.get("jobs_requested"),
        "jobs_used": jobs_used,
        "base_seed": base_seed,
        "worker_seed_first": min(worker_seeds),
        "worker_seed_last": max(worker_seeds),
        "validation_mode": request.get("validation_mode"),
        "user_macro": user_macro,
        "macro_snapshot": snapshot,
        "root": actual_root,
    }


def parse_run_parameters(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not raw_line:
            continue
        fields = raw_line.split("\t")
        require(
            len(fields) == 2 and fields[0],
            f"invalid run_parameters.tsv line {line_number}",
        )
        require(fields[0] not in values, f"duplicate run parameter: {fields[0]}")
        values[fields[0]] = fields[1]
    return values


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-manifest", required=True, type=Path)
    parser.add_argument("--underfill-manifest", required=True, type=Path)
    parser.add_argument("--full-root", required=True, type=Path)
    parser.add_argument("--underfill-root", required=True, type=Path)
    parser.add_argument("--run-parameters", required=True, type=Path)
    parser.add_argument(
        "--artifact",
        action="append",
        default=[],
        nargs=2,
        metavar=("ROLE", "PATH"),
        help="analysis artifact and its stable role name; repeat as needed",
    )
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    script_dir = Path(__file__).resolve().parent
    project_root = script_dir.parents[2]

    full_manifest = load_json(args.full_manifest, "full-fill manifest")
    underfill_manifest = load_json(args.underfill_manifest, "underfill manifest")
    full = validate_run("full_fill", full_manifest, args.full_root, project_root)
    underfill = validate_run(
        "underfill_2L", underfill_manifest, args.underfill_root, project_root
    )

    require(full["events"] == underfill["events"], "configuration event counts differ")
    require(
        set(range(full["worker_seed_first"], full["worker_seed_last"] + 1)).isdisjoint(
            range(underfill["worker_seed_first"], underfill["worker_seed_last"] + 1)
        ),
        "configuration worker seed ranges overlap",
    )
    require(
        full["user_macro"]["sha256"] != underfill["user_macro"]["sha256"],
        "configuration user macros are unexpectedly identical",
    )

    full_request = mapping_at(full_manifest, "request", "full_fill")
    underfill_request = mapping_at(underfill_manifest, "request", "underfill_2L")
    require(
        {k: v for k, v in full_request.items() if k != "base_seed"}
        == {k: v for k, v in underfill_request.items() if k != "base_seed"},
        "run requests differ in fields other than base_seed",
    )

    full_inputs = mapping_at(full_manifest, "inputs", "full_fill")
    underfill_inputs = mapping_at(underfill_manifest, "inputs", "underfill_2L")
    require(full_inputs.keys() == underfill_inputs.keys(), "run input categories differ")
    for key in full_inputs:
        if key not in ALLOWED_INPUT_DIFFERENCES:
            require(full_inputs[key] == underfill_inputs[key], f"common input differs: {key}")

    full_declared = indexed_records(full_inputs.get("declared"), "full.inputs.declared")
    underfill_declared = indexed_records(
        underfill_inputs.get("declared"), "underfill.inputs.declared"
    )
    require(full_declared == underfill_declared, "declared input hashes differ")
    full_chain = indexed_records(full_inputs.get("chain"), "full.inputs.chain")
    underfill_chain = indexed_records(
        underfill_inputs.get("chain"), "underfill.inputs.chain"
    )
    require(full_chain == underfill_chain, "simulation chain hashes differ")

    full_software = mapping_at(full_manifest, "software", "full_fill")
    underfill_software = mapping_at(
        underfill_manifest, "software", "underfill_2L"
    )
    install_lock = full_software.get("install_lock")
    require(isinstance(install_lock, dict) and install_lock, "install lock is missing")
    require(
        install_lock == underfill_software.get("install_lock"),
        "dependency install locks differ",
    )
    require(full_software == underfill_software, "software provenance differs")
    require(
        full_manifest.get("repository") == underfill_manifest.get("repository"),
        "repository provenance differs",
    )
    require(
        full_manifest.get("validation") == underfill_manifest.get("validation"),
        "configuration output schemas or validation summaries differ",
    )

    run_parameters_path = args.run_parameters.resolve()
    require(run_parameters_path.is_file(), "run_parameters.tsv is missing")
    parameters = parse_run_parameters(run_parameters_path)
    expected_parameters = {
        "events_per_configuration": str(full["events"]),
        "jobs": str(full["jobs_requested"]),
        "full_seed": str(full["base_seed"]),
        "underfill_seed": str(underfill["base_seed"]),
    }
    for key, expected in expected_parameters.items():
        require(parameters.get(key) == expected, f"run parameter {key} is inconsistent")
    require(
        Path(parameters.get("full_output", "")).resolve() == args.full_root.resolve(),
        "run parameter full_output is inconsistent",
    )
    require(
        Path(parameters.get("underfill_output", "")).resolve()
        == args.underfill_root.resolve(),
        "run parameter underfill_output is inconsistent",
    )

    output_path = args.output.resolve()
    artifact_records: dict[str, dict[str, object]] = {}
    artifact_paths: set[Path] = set()
    for role, path_text in args.artifact:
        require(ROLE_RE.fullmatch(role) is not None, f"invalid artifact role: {role}")
        require(role not in artifact_records, f"duplicate artifact role: {role}")
        path = Path(path_text).resolve()
        require(path != output_path, "aggregate manifest cannot hash itself")
        require(path not in artifact_paths, f"duplicate artifact path: {path}")
        artifact_paths.add(path)
        artifact_records[role] = file_record(path, project_root)
    require(artifact_records, "at least one analysis artifact is required")

    declared = sorted_records(full_declared)
    chain = sorted_records(full_chain)
    common_inputs = {
        key: full_inputs[key]
        for key in sorted(full_inputs)
        if key not in ALLOWED_INPUT_DIFFERENCES
    }
    common_request = {
        key: full_request[key] for key in sorted(full_request) if key != "base_seed"
    }
    manifest = {
        "schema_version": 1,
        "mode": "ibd_fill_comparison",
        "comparison": {
            "events_per_configuration": full["events"],
            "configurations": {
                "full_fill": {
                    "base_seed": full["base_seed"],
                    "worker_seed_range_inclusive": [
                        full["worker_seed_first"],
                        full["worker_seed_last"],
                    ],
                    "run_manifest": file_record(args.full_manifest, project_root),
                    "user_macro": full["user_macro"],
                    "macro_snapshot": full["macro_snapshot"],
                },
                "underfill_2L": {
                    "base_seed": underfill["base_seed"],
                    "worker_seed_range_inclusive": [
                        underfill["worker_seed_first"],
                        underfill["worker_seed_last"],
                    ],
                    "run_manifest": file_record(
                        args.underfill_manifest, project_root
                    ),
                    "user_macro": underfill["user_macro"],
                    "macro_snapshot": underfill["macro_snapshot"],
                },
            },
        },
        "provenance_checks": {
            "status": "passed",
            "allowed_input_differences": [
                f"inputs.{key}" for key in ALLOWED_INPUT_DIFFERENCES
            ],
            "common_request": common_request,
            "component_sha256": {
                "declared_inputs": canonical_sha256(declared),
                "simulation_chain": canonical_sha256(chain),
                "all_common_inputs": canonical_sha256(common_inputs),
                "software": canonical_sha256(full_software),
                "install_lock": canonical_sha256(install_lock),
                "validation_schema": canonical_sha256(full_manifest["validation"]),
            },
        },
        "common_provenance": {
            "declared_inputs": declared,
            "simulation_chain": chain,
            "compatibility_patch": full_inputs.get("compatibility_patch"),
            "software": full_software,
            "repository": full_manifest.get("repository"),
        },
        "assets": {
            "raw_root": {
                "full_fill": full["root"],
                "underfill_2L": underfill["root"],
            },
            "analysis": {
                role: artifact_records[role] for role in sorted(artifact_records)
            },
            "run_parameters": file_record(run_parameters_path, project_root),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_name(f".{output_path.name}.tmp.{os.getpid()}")
    try:
        temporary.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, output_path)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"comparison manifest: {display_path(output_path, project_root)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ManifestError as error:
        raise SystemExit(f"comparison-manifest: {error}") from error
