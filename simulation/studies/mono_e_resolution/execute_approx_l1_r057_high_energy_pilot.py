#!/usr/bin/env python3
"""Consume the independently approved approximate high-energy pilot dry contract.

This runner cannot design or retune the study.  It accepts exactly one frozen
design/dry pair, never uses --force, and validates every RAT artifact before
advancing to the next node.  The immutable dry manifest is never modified.
"""

from __future__ import annotations

from datetime import datetime, timezone
import subprocess
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from simulation.studies.mono_e_resolution import approx_l1_r057_high_energy_pilot as pilot
from simulation.studies.mono_e_resolution import mono_e_study as mono


DESIGN_SHA256 = "c56657651d640e0343eec8f61c94e79d12d92e7d9ede6931e8b0b7de5cd519cb"
DRY_SHA256 = "10f9590cc53e4fb9b0012b231a4b6abef6afabe164f07e7b302fcbcd15313b62"
AUDIT_SHA256 = "42196f8c49bb468fa16e548091b56a6def074c2640fc59ea94729b8c2850a9aa"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def assert_frozen() -> dict:
    design_path = pilot.DESIGN_DIR / "design.json"
    require(pilot.sha256(design_path) == DESIGN_SHA256, "design SHA changed")
    require(pilot.sha256(pilot.DRY_SNAPSHOT) == DRY_SHA256, "dry SHA changed")
    require(pilot.sha256(pilot.AUDIT_PATH) == AUDIT_SHA256, "audit SHA changed")
    design = pilot.verify_design(design_path)
    dry = pilot.load_json(pilot.DRY_SNAPSHOT)
    require(dry.get("design_sha256") == DESIGN_SHA256, "dry/design lock changed")
    require(dry.get("runs") == pilot.run_specs(design), "dry run specs changed")
    require(
        dry.get("global_collision_audit") == pilot.scan_collisions(dry["runs"]),
        "global collision audit changed",
    )
    return design


def runtime_inputs(spec: dict, design_path: Path) -> list[Path]:
    paths = set(mono.declared_runtime_inputs(spec, design_path))
    paths.update(
        {
            Path(pilot.__file__).resolve(),
            Path(__file__).resolve(),
            pilot.DRY_SNAPSHOT.resolve(),
            pilot.AUDIT_PATH.resolve(),
        }
    )
    return sorted(paths)


def main() -> int:
    design_path = pilot.DESIGN_DIR / "design.json"
    design = assert_frozen()
    dry = pilot.load_json(pilot.DRY_SNAPSHOT)
    live_path = pilot.OUTPUT_DIR / "run_manifest.json"
    require(live_path.read_bytes() == pilot.DRY_SNAPSHOT.read_bytes(), "live dry differs")
    require(not any(pilot.OUTPUT_DIR.rglob("*.root")), "ROOT exists before launch")
    for spec in dry["runs"]:
        output = Path(spec["output"])
        artifacts = [
            output,
            output.with_suffix(".validation.json"),
            output.with_suffix(".manifest.json"),
        ]
        require(not any(path.exists() for path in artifacts), f"artifact exists: {output}")

    manifest = dict(dry)
    manifest["status"] = "running_consume_only_QA_released"
    manifest["approved_dry_manifest"] = {
        "path": str(pilot.DRY_SNAPSHOT.resolve()),
        "sha256": DRY_SHA256,
    }
    manifest["pre_rat_audit"] = {
        "path": str(pilot.AUDIT_PATH.resolve()),
        "sha256": AUDIT_SHA256,
    }
    manifest["execution_driver"] = {
        "path": str(Path(__file__).resolve()),
        "sha256": pilot.sha256(Path(__file__).resolve()),
    }
    manifest["started_utc"] = now()
    for spec in manifest["runs"]:
        spec["status"] = "pending"
    pilot.write_json(live_path, manifest)

    for number, spec in enumerate(manifest["runs"], start=1):
        assert_frozen()
        output = Path(spec["output"])
        artifacts = [
            output,
            output.with_suffix(".validation.json"),
            output.with_suffix(".manifest.json"),
        ]
        require(not any(path.exists() for path in artifacts), f"refuse overwrite: {output}")
        command = [
            str(mono.SIMULATION_DIR / "run.sh"),
            "--macro",
            spec["macro"],
            "--events",
            str(spec["events"]),
            "--jobs",
            str(spec["jobs"]),
            "--seed",
            str(spec["seed"]),
            "--output",
            spec["output"],
            "--validation",
            "outntuple",
        ]
        for path in runtime_inputs(spec, design_path):
            command.extend(["--input", str(path)])
        spec["status"] = "running"
        spec["started_utc"] = now()
        pilot.write_json(live_path, manifest)
        print(f"RUN {number}/12 {spec['point']} seed {spec['seed']}", flush=True)
        subprocess.run(command, cwd=pilot.REPO, check=True)
        valid, reason = mono.validate_run_artifacts(spec, design_path)
        require(valid, f"artifact validation failed for {spec['point']}: {reason}")
        spec["status"] = "complete"
        spec["completed_utc"] = now()
        spec["output_sha256"] = pilot.sha256(output)
        pilot.write_json(live_path, manifest)
        print(f"GREEN {number}/12 {spec['point']} {spec['output_sha256']}", flush=True)

    assert_frozen()
    require(all(row.get("status") == "complete" for row in manifest["runs"]), "incomplete")
    require(sum(int(row["events"]) for row in manifest["runs"]) == 60_000, "event sum")
    manifest["status"] = "complete_metadata_QA_pending"
    manifest["completed_utc"] = now()
    manifest["total_events"] = 60_000
    manifest["immutable_dry_sha256_after"] = pilot.sha256(pilot.DRY_SNAPSHOT)
    manifest["design_sha256_after"] = pilot.sha256(design_path)
    pilot.write_json(live_path, manifest)
    print(f"COMPLETE {live_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
