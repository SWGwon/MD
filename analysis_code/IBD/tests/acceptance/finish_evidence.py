"""Finalize source preservation, artifact fingerprints and observed worker cleanup."""

import hashlib
import json
import platform
import subprocess
from pathlib import Path

from ibd_analysis.jobs.spec import RunSpec, code_snapshot

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("/home/sgwon/MD/results/ibd/gui/S07")


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    before = read(ROOT / "docs/validation/S07_initial_snapshot.json")
    allowed = {
        str(ROOT / p)
        for p in (
            "src/ibd_analysis/io/raw.py",
            "src/ibd_analysis/jobs/access.py",
            "src/ibd_analysis/background/core.py",
            "docs/decisions.md",
        )
    }
    preserved, changes = {}, {}
    for name, old in before["files"].items():
        p = Path(name)
        now = dict(sha256=sha(p), size=p.stat().st_size, mtime_ns=p.stat().st_mtime_ns)
        if now == old:
            preserved[name] = now
        else:
            assert name in allowed, name
            changes[name] = dict(before=old, after=now)
    assert set(changes) == allowed
    results, workers = {}, {}
    for name in (
        "all58_cli_verified",
        "all58_gui_verified",
        "part01_cli_verified",
        "part01_gui_verified_resumed",
    ):
        path = BASE / name
        index, spec, result = (
            read(path / "index.json"),
            RunSpec.read_json(path / "job.json"),
            read(path / "result.json"),
        )
        spec.validate_runtime()
        assert index["complete"] and index["key"] == spec.identity()
        assert spec.scalar_cache is None and spec.reuse_s04 is None
        # Independently recompute every saved checksum; do not just trust reopen.
        for relative, expected in index["files"].items():
            assert sha(path / relative) == expected, relative
        results[name] = dict(
            execution_id=index["key"],
            config_hash=result["config_hash"],
            code_revision=result["code_revision"],
            manifest_hash=result["manifest_hash"],
            files_verified=len(index["files"]),
            benchmark=read(path / "benchmark.json"),
            fingerprints={
                f: sha(path / f)
                for f in (
                    "index.json",
                    "job.json",
                    "config.json",
                    "manifest.json",
                    "result.json",
                    "candidates.parquet",
                    "background.json",
                )
            },
        )
    for path in BASE.glob("*/state.json"):
        state = read(path)
        pid = state.get("worker_pid")
        if pid is not None:
            assert not Path(f"/proc/{pid}").exists(), (path, pid)
            workers[str(path.parent)] = dict(
                pid=pid, final_state=state["state"], process_absent=True
            )
    gui = {}
    for name in ("desktop_part01_verified", "desktop_all58_verified", "offscreen_all58_verified"):
        value = read(BASE / name / "smoke.json")
        assert value["status"] == "passed" and not value["errors"]
        gui[name] = {k: v for k, v in value.items() if k != "states"}
    for name in (
        "S07_day4_comparison_verified.json",
        "S07_background_oracle.json",
        "S07_bootstrap_oracle.json",
        "S07_desktop_waveform.json",
        "S07_cli_waveform_comparison.json",
    ):
        assert read(ROOT / "docs/validation" / name)["status"] == "pass", name
    report = dict(
        status="pass",
        protected_unchanged=preserved,
        authorized_changes=changes,
        code_snapshot=code_snapshot(),
        code_and_test_sha256={
            str(p.relative_to(ROOT)): sha(p)
            for group in ("src", "tests/acceptance")
            for p in (ROOT / group).rglob("*.py")
        },
        platform=platform.platform(),
        python=platform.python_version(),
        git_head=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        final_results=results,
        workers=workers,
        gui=gui,
    )
    (ROOT / "docs/validation/S07_preservation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                status="pass",
                preserved_files=len(preserved),
                authorized_changes=len(changes),
                results=list(results),
                workers_gone=len(workers),
            )
        )
    )


if __name__ == "__main__":
    main()
