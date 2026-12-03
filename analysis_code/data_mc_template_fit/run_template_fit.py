#!/usr/bin/env python3
"""Validate a Cs-137 R_eff grid, compile, and run the common template fit."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SOURCE = HERE / "fit_cs137_template.cpp"
DEFAULT_DATA = REPO / "data/final_module/optical_gel"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fit common R_eff and stochastic resolution to Cs-137 center/+-400 mm"
    )
    parser.add_argument("--run-manifest", required=True, type=Path, action="append")
    parser.add_argument("--data-minus", type=Path,
                        default=DEFAULT_DATA / "Cs137_-40cm_1hr_prod.root")
    parser.add_argument("--data-center", type=Path,
                        default=DEFAULT_DATA / "Cs137_1hr_prod.root")
    parser.add_argument("--data-plus", type=Path,
                        default=DEFAULT_DATA / "Cs137_+40cm_1hr_prod.root")
    parser.add_argument("--background", type=Path,
                        default=DEFAULT_DATA / "background_1hr_prod.root")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--npe-per-charge", type=float, default=0.003047797883)
    parser.add_argument("--bin-width", type=float, default=1.0)
    parser.add_argument("--xmax", type=float, default=400.0)
    parser.add_argument("--background-alpha-scale", type=float, default=1.0)
    parser.add_argument("--rmax", type=float, default=2.0)
    parser.add_argument("--coarse-r-step", type=float, default=0.005)
    parser.add_argument("--coarse-resolution-step", type=float, default=0.05)
    parser.add_argument("--fine-r-step", type=float, default=0.0005)
    parser.add_argument("--fine-resolution-step", type=float, default=0.005)
    parser.add_argument(
        "--interpolate-r", action="store_true",
        help="enable quantile-transport interpolation; default evaluates direct MC nodes only",
    )
    parser.add_argument(
        "--conditional-template-likelihood", action="store_true",
        help=("ignore finite-MC constraints (diagnostic only; primary profiles "
              "latent integer-NPE Poisson expectations)"),
    )
    parser.add_argument(
        "--pool-identical-nodes", action="store_true",
        help="pool independently seeded duplicate (position,R) ROOTs after provenance checks",
    )
    parser.add_argument(
        "--window-preset",
        choices=("w0", "w1", "w2", "w3", "w4", "broad", "wide", "edge-local", "tight"),
        default="w0",
    )
    parser.add_argument(
        "--include-tilt-variant", action="store_true",
        help="run the three-position exponential-tilt diagnostic; never part of the primary fit",
    )
    parser.add_argument("--bootstrap-replicates", type=int, default=0)
    parser.add_argument("--bootstrap-seed", type=int, default=2026082001)
    parser.add_argument(
        "--bootstrap-fixed-r-only", action="store_true",
        help="replay pseudo-data and fit a only at --bootstrap-fixed-r-eff",
    )
    parser.add_argument("--bootstrap-fixed-r-eff", type=float)
    return parser.parse_args()


def checked_file(path: Path) -> Path:
    result = path.expanduser().resolve()
    if not result.is_file() or result.stat().st_size == 0:
        raise FileNotFoundError(f"missing or empty file: {result}")
    return result


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> object:
    return json.loads(checked_file(path).read_text(encoding="utf-8"))


def write_json(path: Path, payload: object) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def compile_fitter(binary: Path) -> dict[str, object]:
    compiler = shutil.which(os.environ.get("CXX", "g++"))
    root_config = shutil.which("root-config")
    if not compiler or not root_config:
        raise RuntimeError("g++/root-config missing; source simulation/env.sh first")
    cflags = subprocess.check_output([root_config, "--cflags"], text=True).split()
    libs = subprocess.check_output([root_config, "--libs"], text=True).split()
    binary.parent.mkdir(parents=True, exist_ok=True)
    # Never ask the linker to truncate the published executable: another fit may
    # currently be executing that inode.  Each caller builds privately and then
    # atomically publishes the completed binary. Concurrent publishers are safe
    # because this target is content-addressed by the fitter source hash.
    with tempfile.TemporaryDirectory(
        prefix=f".{binary.name}.build.", dir=binary.parent
    ) as build_directory:
        candidate = Path(build_directory) / binary.name
        command = [
            compiler, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pedantic",
            *cflags, str(SOURCE), "-o", str(candidate), *libs,
        ]
        subprocess.run(command, check=True)
        os.replace(candidate, binary)

    return {
        "command": command,
        "published_binary": str(binary),
        "published_binary_sha256": sha256(binary),
        "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
        "root_version": subprocess.check_output([root_config, "--version"], text=True).strip(),
    }


def normalize_grid(
    run_manifests: list[Path], output: Path, pool_identical_nodes: bool = False
) -> tuple[list[dict[str, object]], dict[str, object]]:
    all_runs: list[object] = []
    for run_manifest in run_manifests:
        payload = load_json(run_manifest)
        if not isinstance(payload, dict) or not isinstance(payload.get("runs"), list):
            raise ValueError(f"run manifest has no runs array: {run_manifest}")
        for run in payload["runs"]:
            if not isinstance(run, dict):
                all_runs.append(run)
                continue
            tagged = dict(run)
            tagged["_run_manifest_path"] = str(run_manifest)
            all_runs.append(tagged)
    rows: list[dict[str, object]] = []
    fixed_reference: dict[str, object] | None = None
    fixed_ignored = {"source_x_mm", "ptfe_wet_flat_reflectivity", "ptfe_dry_flat_reflectivity"}
    for run in all_runs:
        if not isinstance(run, dict) or run.get("source") != "Cs137":
            continue
        if run.get("status") != "complete":
            raise ValueError(f"incomplete Cs137 run: {run.get('point')}")
        root_path = checked_file(Path(str(run["output"])))
        root_hash = sha256(root_path)
        if run.get("output_sha256") != root_hash:
            raise ValueError(f"run-manifest ROOT hash mismatch: {root_path}")
        validation_path = checked_file(root_path.with_name("Cs137.validation.json"))
        validation = load_json(validation_path)
        if not isinstance(validation, dict) or not validation.get("ok"):
            raise ValueError(f"failed ROOT validation: {validation_path}")
        expected_events = run.get("events")
        for field in ("output_entries", "processed_ds_events", "expected_ds_events"):
            if validation.get(field) != expected_events:
                raise ValueError(
                    f"{field} != declared events in {validation_path}: "
                    f"{validation.get(field)} != {expected_events}"
                )
        rat_manifest_path = checked_file(root_path.with_name("Cs137.manifest.json"))
        rat_manifest = load_json(rat_manifest_path)
        if not isinstance(rat_manifest, dict):
            raise ValueError(f"malformed RAT manifest: {rat_manifest_path}")
        if rat_manifest.get("assets", {}).get("output", {}).get("sha256") != root_hash:
            raise ValueError(f"RAT manifest output hash mismatch: {rat_manifest_path}")
        if rat_manifest.get("validation", {}).get("ok") is not True:
            raise ValueError(f"RAT manifest embeds failed validation: {rat_manifest_path}")
        workers = rat_manifest.get("workers")
        if not isinstance(workers, list) or len(workers) != run.get("jobs"):
            raise ValueError(f"worker count mismatch: {rat_manifest_path}")
        worker_events = [worker.get("events") for worker in workers if isinstance(worker, dict)]
        worker_seeds = [worker.get("seed") for worker in workers if isinstance(worker, dict)]
        if len(worker_events) != len(workers) or sum(worker_events) != expected_events:
            raise ValueError(f"worker event sum mismatch: {rat_manifest_path}")
        if len(worker_seeds) != len(workers) or len(set(worker_seeds)) != len(worker_seeds):
            raise ValueError(f"worker seeds are missing or non-unique: {rat_manifest_path}")
        if min(worker_seeds) != run.get("seed") or max(worker_seeds) != run.get("seed_last_worker"):
            raise ValueError(f"worker seed range mismatch: {rat_manifest_path}")
        parameters_path = checked_file(Path(str(run["parameters_file"])))
        parameter_payload = load_json(parameters_path)
        if not isinstance(parameter_payload, dict) or not isinstance(
            parameter_payload.get("parameters"), dict
        ):
            raise ValueError(f"malformed parameters file: {parameters_path}")
        parameters = parameter_payload["parameters"]
        wet = parameters.get("ptfe_wet_flat_reflectivity")
        dry = parameters.get("ptfe_dry_flat_reflectivity")
        if not isinstance(wet, (int, float)) or not isinstance(dry, (int, float)):
            raise ValueError(f"non-flat PTFE point is not valid for interpolation: {parameters_path}")
        if abs(float(wet) - float(dry)) > 1e-12:
            raise ValueError(f"wet/dry reflectivity not tied: {parameters_path}")
        x_mm = float(parameters["source_x_mm"])
        if x_mm not in {-400.0, 0.0, 400.0}:
            raise ValueError(f"unexpected source position {x_mm}: {parameters_path}")
        fixed = {key: value for key, value in parameters.items() if key not in fixed_ignored}
        if fixed_reference is None:
            fixed_reference = fixed
        elif fixed != fixed_reference:
            raise ValueError(f"non-scanned optical parameters differ: {parameters_path}")
        events = run.get("events")
        if not isinstance(events, int) or events < 100_000:
            raise ValueError(f"at least 100000 events/node are required: {run.get('point')}")
        rows.append({
            "position_mm": x_mm,
            "reflectivity": float(wet),
            "mc_root": str(root_path),
            "parameters_file": str(parameters_path),
            "events": events,
            "root_sha256": root_hash,
            "parameters_sha256": sha256(parameters_path),
            "validation_path": str(validation_path),
            "validation_sha256": sha256(validation_path),
            "rat_manifest_path": str(rat_manifest_path),
            "rat_manifest_sha256": sha256(rat_manifest_path),
            "run_manifest_path": str(run.get("_run_manifest_path")),
            "worker_seeds": worker_seeds,
        })

    grouped: dict[tuple[float, float], list[dict[str, object]]] = {}
    for row in rows:
        key = (float(row["position_mm"]), float(row["reflectivity"]))
        grouped.setdefault(key, []).append(row)
    pooled_nodes: list[dict[str, object]] = []
    if pool_identical_nodes:
        pooled_rows: list[dict[str, object]] = []
        for key, members in grouped.items():
            # Repeated manifest arguments must not double-count the same ROOT.
            unique_by_hash = {str(member["root_sha256"]): member for member in members}
            unique_members = list(unique_by_hash.values())
            seeds = [
                int(seed)
                for member in unique_members
                for seed in member["worker_seeds"]
            ]
            if len(seeds) != len(set(seeds)):
                raise ValueError(
                    f"pooled duplicate node has overlapping worker seeds: {key}"
                )
            pooled_rows.extend(unique_members)
            pooled_nodes.append({
                "position_mm": key[0],
                "reflectivity": key[1],
                "members": [
                    {
                        "mc_root": member["mc_root"],
                        "root_sha256": member["root_sha256"],
                        "events": member["events"],
                        "worker_seeds": member["worker_seeds"],
                        "run_manifest_path": member["run_manifest_path"],
                        "rat_manifest_path": member["rat_manifest_path"],
                        "rat_manifest_sha256": member["rat_manifest_sha256"],
                    }
                    for member in unique_members
                ],
                "total_events": sum(int(member["events"])
                                    for member in unique_members),
            })
        rows = pooled_rows
    else:
        deduplicated: dict[tuple[float, float], dict[str, object]] = {}
        for key, members in grouped.items():
            for row in members:
                previous = deduplicated.get(key)
                if previous is None or int(row["events"]) > int(previous["events"]):
                    deduplicated[key] = row
                elif int(row["events"]) == int(previous["events"]) and (
                    row["root_sha256"] != previous["root_sha256"]
                ):
                    raise ValueError(
                        f"ambiguous duplicate MC node with equal statistics: {key}"
                    )
        rows = list(deduplicated.values())
    rows.sort(key=lambda row: (float(row["position_mm"]), float(row["reflectivity"])))
    positions = sorted({float(row["position_mm"]) for row in rows})
    if positions != [-400.0, 0.0, 400.0]:
        raise ValueError(f"required positions missing: found {positions}")
    node_sets = {
        x: sorted({
            float(row["reflectivity"])
            for row in rows if float(row["position_mm"]) == x
        })
        for x in positions
    }
    if any(values != node_sets[-400.0] for values in node_sets.values()):
        raise ValueError(f"reflectivity nodes differ by position: {node_sets}")
    if len(node_sets[-400.0]) < 2:
        raise ValueError("at least two reflectivity nodes per position are required")

    with output.open("w", encoding="utf-8") as stream:
        stream.write("position_mm\treflectivity\tmc_root\n")
        for row in rows:
            stream.write(
                f"{row['position_mm']:.12g}\t{row['reflectivity']:.12g}\t{row['mc_root']}\n"
            )
    metadata: dict[str, object] = {
        "positions_mm": positions,
        "reflectivity_nodes": node_sets[-400.0],
        "fixed_parameters": fixed_reference,
        "rows": rows,
        "pool_identical_nodes": pool_identical_nodes,
        "pooled_nodes": pooled_nodes,
    }
    return rows, metadata


def main() -> int:
    args = parse_args()
    run_manifests = [checked_file(path) for path in args.run_manifest]
    data_paths = {
        "minus": checked_file(args.data_minus),
        "center": checked_file(args.data_center),
        "plus": checked_file(args.data_plus),
        "background": checked_file(args.background),
    }
    output = args.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    normalized_grid = output / "normalized_grid.tsv"
    _, grid_metadata = normalize_grid(
        run_manifests, normalized_grid,
        pool_identical_nodes=args.pool_identical_nodes,
    )
    fixed_parameters = grid_metadata.get("fixed_parameters")
    pmt_convention: dict[str, object] | None = None
    if isinstance(fixed_parameters, dict):
        pmt0 = fixed_parameters.get("pmt0_efficiency_corr")
        pmt1 = fixed_parameters.get("pmt1_efficiency_corr")
        if isinstance(pmt0, (int, float)) and isinstance(pmt1, (int, float)):
            geometric_mean = math.sqrt(float(pmt0) * float(pmt1))
            pmt_convention = {
                "pmt0_efficiency_corr": float(pmt0),
                "pmt1_efficiency_corr": float(pmt1),
                "ratio_pmt0_over_pmt1": float(pmt0) / float(pmt1),
                "geometric_mean": geometric_mean,
                "geometric_mean_one": abs(geometric_mean - 1.0) < 1e-9,
                "interpretation": (
                    "R_eff remains conditional on this convention. A non-unit common "
                    "normalization derived from the same Cs data is degenerate with R_eff."
                ),
            }
            if not pmt_convention["geometric_mean_one"]:
                print(
                    "WARNING: per-PMT correction geometric mean is not one; "
                    "treat R_eff as legacy conditional validation, not finalized calibration"
                )

    source_hash = sha256(checked_file(SOURCE))
    binary = Path(tempfile.gettempdir()) / f"md_cs137_template_fit_{source_hash[:16]}"
    build = compile_fitter(binary)
    command = [
        str(binary),
        "--grid", str(normalized_grid),
        "--data-minus", str(data_paths["minus"]),
        "--data-center", str(data_paths["center"]),
        "--data-plus", str(data_paths["plus"]),
        "--background", str(data_paths["background"]),
        "--output", str(output),
        "--npe-per-charge", str(args.npe_per_charge),
        "--bin-width", str(args.bin_width),
        "--xmax", str(args.xmax),
        "--background-alpha-scale", str(args.background_alpha_scale),
        "--rmax", str(args.rmax),
        "--coarse-r-step", str(args.coarse_r_step),
        "--coarse-resolution-step", str(args.coarse_resolution_step),
        "--fine-r-step", str(args.fine_r_step),
        "--fine-resolution-step", str(args.fine_resolution_step),
        "--bootstrap-replicates", str(args.bootstrap_replicates),
        "--bootstrap-seed", str(args.bootstrap_seed),
    ]
    if not args.interpolate_r:
        command.append("--direct-nodes-only")
    if args.pool_identical_nodes:
        command.append("--pool-identical-nodes")
    if args.conditional_template_likelihood:
        command.append("--conditional-template-likelihood")
    if args.bootstrap_fixed_r_only:
        if args.bootstrap_fixed_r_eff is None:
            raise ValueError(
                "--bootstrap-fixed-r-only requires --bootstrap-fixed-r-eff"
            )
        command.extend([
            "--bootstrap-fixed-r-only",
            "--bootstrap-fixed-r-eff", str(args.bootstrap_fixed_r_eff),
        ])
    elif args.bootstrap_fixed_r_eff is not None:
        raise ValueError(
            "--bootstrap-fixed-r-eff is only valid with --bootstrap-fixed-r-only"
        )
    windows = {
        # Derived once from the pilot empirical edge markers, then frozen.
        # No empirical edge coordinate is re-fitted inside the template fit.
        "broad": ((61, 128), (30, 62), (79, 163)),       # 0.65--1.35
        "wide": ((66, 123), (32, 60), (85, 157)),        # 0.70--1.30
        "edge-local": ((71, 118), (35, 58), (91, 151)),  # 0.75--1.25 primary
        "tight": ((76, 114), (37, 55), (97, 145)),       # 0.80--1.20
        "w0": ((71, 118), (35, 58), (91, 151)),          # 0.75--1.25 primary
        "w1": ((66, 118), (32, 58), (85, 151)),          # low edge 0.70
        "w2": ((76, 118), (37, 58), (97, 151)),          # low edge 0.80
        "w3": ((71, 114), (35, 55), (91, 145)),          # high edge 1.20
        "w4": ((71, 123), (35, 60), (91, 157)),          # high edge 1.30
    }[args.window_preset]
    command.extend([
        "--window-m400-low", str(windows[0][0]),
        "--window-m400-high", str(windows[0][1]),
        "--window-center-low", str(windows[1][0]),
        "--window-center-high", str(windows[1][1]),
        "--window-p400-low", str(windows[2][0]),
        "--window-p400-high", str(windows[2][1]),
    ])
    subprocess.run(command, check=True)

    tilt_command: list[str] | None = None
    if args.include_tilt_variant:
        tilt_output = output / "tilt_variant"
        tilt_output.mkdir(parents=True, exist_ok=True)
        tilt_command = list(command)
        output_index = tilt_command.index("--output") + 1
        tilt_command[output_index] = str(tilt_output)
        tilt_command.append("--allow-position-tilt")
        if "--conditional-template-likelihood" not in tilt_command:
            tilt_command.append("--conditional-template-likelihood")
        tilt_command.extend(["--bootstrap-replicates", "0"])
        subprocess.run(tilt_command, check=True)
        primary_fit = json.loads((output / "fit_result.json").read_text(encoding="utf-8"))
        tilt_fit = json.loads((tilt_output / "fit_result.json").read_text(encoding="utf-8"))
        delta = float(primary_fit["best_fit"]["deviance"]) - float(
            tilt_fit["best_fit"]["deviance"]
        )
        # Chi-square survival for three added tilt parameters.  This is only a
        # diagnostic asymptotic LRT because the absolute model GOF is imperfect.
        lrt_p = (
            math.erfc(math.sqrt(max(0.0, delta) / 2.0))
            + math.sqrt(2.0 * max(0.0, delta) / math.pi) * math.exp(-0.5 * max(0.0, delta))
        )
        write_json(output / "MODEL_COMPARISON.json", {
            "schema_version": 1,
            "primary": {
                "R_eff": primary_fit["best_fit"]["R_eff"],
                "r_extra": primary_fit["best_fit"]["r_extra"],
                "deviance": primary_fit["best_fit"]["deviance"],
                "ndf": primary_fit["best_fit"]["ndf_nominal"],
            },
            "position_tilt_variant": {
                "R_eff": tilt_fit["best_fit"]["R_eff"],
                "r_extra": tilt_fit["best_fit"]["r_extra"],
                "deviance": tilt_fit["best_fit"]["deviance"],
                "ndf": tilt_fit["best_fit"]["ndf_nominal"],
                "tilts": [position["exponential_tilt_nuisance"]
                          for position in tilt_fit["positions"]],
            },
            "asymptotic_lrt_diagnostic": {
                "delta_deviance": delta,
                "added_parameters": 3,
                "chi2_3df_survival": lrt_p,
                "caution": "diagnostic only when absolute model GOF is poor",
            },
        })

    artifact_names = [
        "normalized_grid.tsv", "fit_result.json", "profile_surface.tsv",
        "diagnostics.root", "template_fit_overlays.png", "template_fit_overlays.pdf",
        "RESULTS.md",
    ]
    if tilt_command is not None:
        artifact_names.extend([
            "MODEL_COMPARISON.json",
            "tilt_variant/fit_result.json", "tilt_variant/profile_surface.tsv",
            "tilt_variant/diagnostics.root", "tilt_variant/template_fit_overlays.png",
            "tilt_variant/template_fit_overlays.pdf", "tilt_variant/RESULTS.md",
        ])
    if args.bootstrap_replicates > 0:
        artifact_names.extend([
            "bootstrap.tsv", "bootstrap_summary.json",
            "bootstrap_r_extra_fixed_R_eff.txt",
        ])
    provenance = {
        "schema_version": 1,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "background_alpha_scale": args.background_alpha_scale,
        "run_manifests": [
            {"path": str(path), "sha256": sha256(path)} for path in run_manifests
        ],
        "grid": grid_metadata,
        "pmt_efficiency_convention": pmt_convention,
        "data": {
            key: {"path": str(path), "sha256": sha256(path)}
            for key, path in data_paths.items()
        },
        "code": {
            "source": str(SOURCE),
            "source_sha256": source_hash,
            "wrapper": str(Path(__file__).resolve()),
            "wrapper_sha256": sha256(Path(__file__).resolve()),
        },
        "build": build,
        "fit_command": command,
        "tilt_fit_command": tilt_command,
        "artifacts": {
            name: sha256(checked_file(output / name)) for name in artifact_names
        },
    }
    write_json(output / "PROVENANCE.json", provenance)
    print(f"Wrote common template fit to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
