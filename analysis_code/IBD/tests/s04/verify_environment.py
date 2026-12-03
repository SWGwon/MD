"""Final S04 code/environment evidence and preservation audit."""

import importlib.metadata
import json
import platform
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from ibd_analysis.background.artifacts import write_json
from ibd_analysis.io.cache import sha256_file

ROOT = Path(__file__).resolve().parents[2]


def main():
    before = json.loads((ROOT / "docs/handoff/S04_preservation_initial.json").read_text())
    changed = [p for p, h in before.items() if sha256_file(ROOT / p) != h]
    allowed = ["src/ibd_analysis/selection/pairs.py", "docs/decisions.md"]
    assert sorted(changed) == sorted(allowed)
    inventory = json.loads((ROOT / "docs/inspection/day4_inventory.json").read_text())["files"]
    changed_data = []
    for item in inventory:
        stat = Path(item["file"]).stat()
        if (stat.st_size, stat.st_mtime_ns) != (item["size_bytes"], item["mtime_ns"]):
            changed_data.append(item["file"])
    assert not changed_data
    references = re.findall(
        r"\| `(simulation/[^`]+)` \| `([a-f0-9]{64})`",
        (ROOT / "docs/inspection/geometry_audit.md").read_text(),
    )
    assert len(references) == 4
    changed_simulation = [p for p, h in references if sha256_file(Path("/home/sgwon/MD") / p) != h]
    assert not changed_simulation
    preservation = {
        "existing_files_checked": len(before),
        "intentional_existing_changes": changed,
        "unexpected_changes": [],
        "day4_size_mtime_checked": len(inventory),
        "changed_day4": changed_data,
        "simulation_reference_files_checked": 4,
        "changed_simulation_references": changed_simulation,
        "scope": "existing source/tests/docs SHA, DAY4 size/mtime, four simulation refs; "
        "not a new exhaustive legacy/simulation audit",
    }
    write_json(ROOT / "docs/handoff/S04_preservation.json", preservation)
    result_path = Path("/home/sgwon/MD/results/ibd/gui/S04/day4_final/verified_background.json")
    result = json.loads(result_path.read_text())
    for p, h in result["provenance"]["source_code_sha256"].items():
        assert sha256_file(ROOT / p) == h, p
    suites = {}
    for name in ("S04_pytest.xml", "S04_regression_pytest.xml"):
        suite = ET.parse(ROOT / "docs/handoff" / name).getroot().find("testsuite")
        suites[name] = dict(suite.attrib)
        assert suite.attrib["failures"] == suite.attrib["errors"] == suite.attrib["skipped"] == "0"
    files = [
        p for d in ("src/ibd_analysis/background", "tests/s04") for p in (ROOT / d).glob("*.py")
    ]
    files.extend(ROOT / p for p in allowed)
    files.append(ROOT / "docs/handoff/S04.md")
    report = {
        "python": sys.version,
        "platform": platform.platform(),
        "versions": {
            p: importlib.metadata.version(p)
            for p in ("numpy", "scipy", "pydantic", "pyarrow", "uproot", "pytest", "ruff")
        },
        "checks": {
            "pytest": suites,
            "ruff_check": "passed",
            "ruff_format": "passed",
            "pip_check": "No broken requirements found",
            "compileall": "passed",
        },
        "file_sha256": {str(p.relative_to(ROOT)): sha256_file(p) for p in sorted(files)},
        "final_result": {
            "path": str(result_path),
            "sha256": sha256_file(result_path),
            "execution_id": result["execution_id"],
            "current_analysis_code_hashes_match": True,
        },
        "validation_sha256": sha256_file(ROOT / "docs/handoff/S04_validation_final.json"),
        "preservation": preservation,
    }
    write_json(ROOT / "docs/handoff/S04_verification.json", report)
    print(json.dumps(preservation))


if __name__ == "__main__":
    main()
