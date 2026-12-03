#!/usr/bin/env python3
"""Exercise production Co/Cs provenance gates without opening detector data."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile


PMT0 = 1.1545479515879176
PMT1 = 0.8661398590025138


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def parameters() -> dict[str, object]:
    return {
        "ptfe_wet_scale": 1.0,
        "ptfe_dry_scale": 1.0,
        "ptfe_wet_flat_reflectivity": 0.56,
        "ptfe_dry_flat_reflectivity": 0.56,
        "ptfe_wet_coverage": 1.0,
        "ptfe_dry_coverage": 1.0,
        "gdls_attenuation_scale": 2.0,
        "gdls_abs_length_mm": None,
        "gdls_force_full_record_override": False,
        "light_yield_ph_per_mev": 8000.0,
        "pmt_pde_scale": 1.0,
        "pmt0_efficiency_corr": PMT0,
        "pmt1_efficiency_corr": PMT1,
        "rtv_abs_length_mm": None,
        "source_x_mm": 0.0,
    }


def declared_inputs(parameter_path: Path, design_label: str) -> list[dict[str, str]]:
    return [
        {"path": str(parameter_path), "sha256": sha256(parameter_path)},
        {
            "path": "/repo/simulation/ratdb/MD/OPTICS.ratdb",
            "sha256": "base-optics-sha",
        },
        {
            "path": (
                f"/repo/simulation/studies/{design_label}/node/"
                "GdLS_RENE_override.ratdb"
            ),
            "sha256": "identical-full-record-override-sha",
        },
    ]


def manifest(
    *, source: str, output: Path, parameter_path: Path, design_label: str, seed: int
) -> dict[str, object]:
    return {
        "validation": {"ok": True},
        "request": {"events": 3, "jobs_used": 2},
        "assets": {"output": {"path": str(output), "sha256": sha256(output)}},
        "inputs": {
            "user_macro": {"path": f"/fixture/{source}.mac"},
            "declared": declared_inputs(parameter_path, design_label),
            "compatibility_patch": {"sha256": "same-patch"},
        },
        "software": {"install_lock": {"rat": "same-install"}},
        "workers": [
            {"index": 0, "seed": seed, "events": 2},
            {"index": 1, "seed": seed + 1, "events": 1},
        ],
    }


def expect_error(callback, phrase: str) -> None:
    try:
        callback()
    except ValueError as error:
        if phrase not in str(error):
            raise AssertionError((phrase, str(error))) from error
    else:
        raise AssertionError(f"expected ValueError containing {phrase!r}")


def main() -> int:
    if len(sys.argv) != 2:
        raise RuntimeError("usage: test_validate_mc_fixture.py RUNNER")
    runner_path = Path(sys.argv[1]).resolve()
    spec = importlib.util.spec_from_file_location("co60_holdout_wrapper", runner_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    with tempfile.TemporaryDirectory(prefix="md_co60_validate_fixture_") as raw:
        root = Path(raw)
        co_root = root / "co" / "Co60.root"
        cs_root = root / "cs" / "Cs137.root"
        co_root.parent.mkdir(parents=True)
        cs_root.parent.mkdir(parents=True)
        co_root.write_bytes(b"synthetic Co MC provenance fixture\n")
        cs_root.write_bytes(b"synthetic Cs MC provenance fixture\n")

        co_parameters = co_root.parent / "parameters.json"
        cs_parameters = cs_root.parent / "parameters.json"
        write_json(co_parameters, {"parameters": parameters()})
        write_json(cs_parameters, {"parameters": parameters()})

        co_manifest = manifest(
            source="Co60",
            output=co_root,
            parameter_path=co_parameters,
            design_label="co_design",
            seed=1190000001,
        )
        cs_manifest = manifest(
            source="Cs137",
            output=cs_root,
            parameter_path=cs_parameters,
            design_label="cs_design",
            seed=1180400001,
        )
        write_json(co_root.with_name("Co60.manifest.json"), co_manifest)
        write_json(cs_root.with_name("Cs137.manifest.json"), cs_manifest)
        write_json(
            co_root.with_name("Co60.validation.json"),
            {
                "ok": True,
                "output_entries": 3,
                "processed_ds_events": 3,
                "expected_ds_events": 3,
            },
        )

        validated = module.validate_mc(
            co_root, 0.56, 2.0, PMT0, PMT1, 1,
            cs_root.with_name("Cs137.manifest.json"),
        )
        assert validated["entries"] == 3
        assert validated["expected_optical_point"]["pmt_efficiency_corr_id0_id1"] == [
            PMT0, PMT1
        ]
        reference = validated["final_center_cs_reference"]
        assert reference["worker_seeds_disjoint_from_co"] is True
        assert (
            "generated_full_record/GdLS_RENE_override.ratdb"
            in reference["ratdb_asset_hashes"]
        )

        expect_error(
            lambda: module.validate_mc(
                co_root, 0.56, 2.0, 1.1545479515879173, PMT1, 1,
                cs_root.with_name("Cs137.manifest.json"),
            ),
            "PMT correction mismatch",
        )

        overlapping = copy.deepcopy(cs_manifest)
        overlapping["workers"][0]["seed"] = 1190000001
        write_json(cs_root.with_name("Cs137_overlap.manifest.json"), overlapping)
        expect_error(
            lambda: module.validate_mc(
                co_root, 0.56, 2.0, PMT0, PMT1, 1,
                cs_root.with_name("Cs137_overlap.manifest.json"),
            ),
            "worker seeds overlap",
        )

        mismatched_ratdb = copy.deepcopy(cs_manifest)
        for row in mismatched_ratdb["inputs"]["declared"]:
            if row["path"].endswith("GdLS_RENE_override.ratdb"):
                row["sha256"] = "different-full-record-override-sha"
        write_json(cs_root.with_name("Cs137_ratdb_mismatch.manifest.json"), mismatched_ratdb)
        expect_error(
            lambda: module.validate_mc(
                co_root, 0.56, 2.0, PMT0, PMT1, 1,
                cs_root.with_name("Cs137_ratdb_mismatch.manifest.json"),
            ),
            "RATDB asset hashes differ",
        )

    print(
        "production validation fixture passed: exact optical parameters, "
        "path-independent full-record role, software/patch, and disjoint seeds"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
