"""Contract validation and the shared S06 analysis/GUI pipeline."""

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .campaign.models import Campaign, DetectorConfiguration, MeasurementContext, Position, Run
from .contracts import (
    AnalysisConfig,
    AnalysisResult,
    CandidatePair,
    DatasetManifest,
    EventFeatures,
    ExposureSummary,
    Segment,
    VetoTag,
    validate_config_for_manifest,
)

SCHEMAS = {
    cls.__name__: cls
    for cls in (
        AnalysisConfig,
        DatasetManifest,
        Segment,
        EventFeatures,
        VetoTag,
        CandidatePair,
        ExposureSummary,
        AnalysisResult,
        Campaign,
        DetectorConfiguration,
        MeasurementContext,
        Position,
        Run,
    )
}


def add_run_arguments(parser):
    parser.add_argument("--job", type=Path, help="saved S06 RunSpec JSON")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument(
        "--config", type=Path, help="required explicit analysis config; no fixture defaults"
    )
    parser.add_argument("--features", type=Path)
    parser.add_argument("--background", type=Path)
    parser.add_argument("--gain-contexts", type=Path)
    parser.add_argument("--parts", nargs="+", type=int)
    parser.add_argument(
        "--preview", action="store_true", help="whole explicitly chosen parts with all context"
    )
    parser.add_argument("--scalar-cache", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--reuse-s04", type=Path)
    parser.add_argument("--waveforms", type=Path, help="explicit source/RAW/cache binding JSON")
    parser.add_argument("--chunk", type=int)
    parser.add_argument("--output", type=Path)


def spec_from_args(args):
    from .background import BackgroundConfig
    from .contracts import ArtifactRef
    from .features import FeatureSettings
    from .io.cache import sha256_file
    from .jobs.spec import RunSpec
    from .jobs.storage import read_json

    if args.job:
        if any(
            getattr(args, key)
            for key in (
                "manifest",
                "config",
                "features",
                "background",
                "gain_contexts",
                "parts",
                "preview",
                "scalar_cache",
                "reuse_s04",
                "waveforms",
            )
        ):
            raise ValueError(
                "--job is an exact snapshot; do not combine it with analysis input overrides"
            )
        spec = RunSpec.read_json(args.job)
        updates = {}
        if args.chunk is not None:
            updates["chunk_entries"] = args.chunk
        if args.cache is not None:
            updates["cache_directory"] = str(args.cache.resolve())
        return spec.validated_replace(**updates)
    if not args.manifest or not args.config:
        raise ValueError("--manifest and explicit --config are required (or --job)")
    if args.preview and not args.parts:
        raise ValueError("preview requires explicit --parts; individual events are never thinned")
    manifest = DatasetManifest.read_json(args.manifest)
    return RunSpec(
        manifest=manifest,
        config=AnalysisConfig.read_json(args.config),
        parts=tuple(args.parts or [f.part for f in manifest.files]),
        mode="preview" if args.preview else "full",
        features=FeatureSettings.read_json(args.features) if args.features else FeatureSettings(),
        background=BackgroundConfig.read_json(args.background)
        if args.background
        else BackgroundConfig(),
        gain_context_ids=read_json(args.gain_contexts) if args.gain_contexts else {},
        calibration_base=str(args.config.parent.resolve()),
        scalar_cache=str(args.scalar_cache.resolve()) if args.scalar_cache else None,
        cache_directory=str((args.cache or Path("cache/S06")).resolve()),
        reuse_s04=str(args.reuse_s04.resolve()) if args.reuse_s04 else None,
        chunk_entries=args.chunk if args.chunk is not None else 100_000,
        waveform_links=ArtifactRef(
            path=str(args.waveforms.resolve()), sha256=sha256_file(args.waveforms), format="json"
        )
        if args.waveforms
        else None,
    )


def run_command(spec, output, *, resume=False):
    from .jobs.worker import JobHandle

    handle = JobHandle(spec, output, resume=resume)
    interrupted = False
    try:
        while True:
            try:
                for message in handle.poll():
                    print(json.dumps(message, ensure_ascii=False, allow_nan=False), flush=True)
                    if message.get("terminal"):
                        return (
                            0
                            if message["state"] == "complete"
                            else 130
                            if message["state"] == "cancelled"
                            else 2
                        )
                time.sleep(0.05)
            except KeyboardInterrupt:
                if interrupted:
                    return 130
                interrupted = True
                handle.cancel()
                print(
                    json.dumps(
                        {"state": "cancelling", "message": "SIGINT; retaining sealed checkpoints"}
                    ),
                    flush=True,
                )
    finally:
        handle.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="IBD analysis: shared CLI/GUI pipeline")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    cfg = commands.add_parser("validate-config", help="validate and print normalized config/hash")
    cfg.add_argument("path")
    cfg.add_argument(
        "--manifest", help="also validate dataset capabilities and calibration coverage"
    )
    manifest_parser = commands.add_parser(
        "validate-manifest", help="validate and print manifest/hash"
    )
    manifest_parser.add_argument("path")
    manifest_parser.add_argument("--analysis-ready", action="store_true")
    schema = commands.add_parser("schema", help="print JSON Schema for a public contract")
    schema.add_argument("name", choices=sorted(SCHEMAS))
    truck = commands.add_parser(
        "truck-prepare", help="freeze completed truck ROOT inputs and source/PSD profiles"
    )
    truck.add_argument("inputs", nargs="+", help="ROOT paths or quoted glob patterns")
    truck.add_argument("--output", required=True, type=Path)
    truck.add_argument(
        "--reference",
        type=Path,
        help="frozen PsdSelection JSON (default: bundled 0.6% source reference)",
    )
    truck.add_argument("--label", default="truck")
    truck.add_argument(
        "--metadata-directory",
        type=Path,
        help="directory of raw-digest-bound .dat.run.json/.dat.config.conf sidecars",
    )
    run = commands.add_parser("run", help="run S01–S04 in a worker process")
    add_run_arguments(run)
    resume = commands.add_parser("resume", help="resume a cancelled/failed OUTPUT.work checkpoint")
    resume.add_argument("output", type=Path)
    reopen = commands.add_parser("open", help="verify and reopen a completed result")
    reopen.add_argument("output", type=Path)
    export = commands.add_parser("export", help="copy a verified result with CSV/figures/report")
    export.add_argument("result", type=Path)
    export.add_argument("--output", type=Path, required=True, help="new bundle directory")
    verify = commands.add_parser("verify-export", help="verify checksums and exact CSV round trip")
    verify.add_argument("output", type=Path)
    detail = commands.add_parser(
        "detail", help="exact candidate source scalar / verified waveform lookup"
    )
    detail.add_argument("output", type=Path)
    detail.add_argument("--pair-id", required=True)
    detail.add_argument("--waveforms", type=Path)
    detail.add_argument("--include-samples", action="store_true")
    gui = commands.add_parser("gui", help="launch the same pipeline in Qt")
    add_run_arguments(gui)
    gui.add_argument("--result", type=Path)
    gui.add_argument(
        "--data", nargs="+", type=Path, help="open new-analysis screen with ROOT files/folders"
    )
    gui.add_argument("--metadata-directory", type=Path, help="optional acquisition sidecar folder")
    gui.add_argument("--offscreen", action="store_true")
    gui.add_argument("--campaign", type=Path, help="open a field project; usable without a result")
    campaign_new = commands.add_parser("campaign-new", help="create an empty field campaign")
    campaign_new.add_argument("--id", required=True)
    campaign_new.add_argument("--label", required=True)
    campaign_new.add_argument("--output", type=Path, required=True)
    campaign_validate = commands.add_parser("campaign-validate", help="validate field conditions")
    campaign_validate.add_argument("project", type=Path)
    campaign_import = commands.add_parser(
        "campaign-import", help="verify ROOT inputs and register a run manifest"
    )
    campaign_import.add_argument("project", type=Path)
    campaign_import.add_argument("--run", required=True)
    campaign_import.add_argument("--output", type=Path, required=True)
    campaign_compare = commands.add_parser(
        "campaign-compare", help="verify and compare full-run candidate rates"
    )
    campaign_compare.add_argument("project", type=Path)
    campaign_compare.add_argument("--output", type=Path)
    campaign_psd = commands.add_parser(
        "campaign-psd", help="exploratory ROOT waveform tail/total distributions"
    )
    campaign_psd.add_argument("project", type=Path)
    campaign_psd.add_argument("--runs", nargs="+", required=True)
    campaign_psd.add_argument("--settings", type=Path)
    campaign_psd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "truck-prepare":
            from .jobs.truck import prepare_truck

            value = prepare_truck(
                args.inputs,
                args.output,
                reference=args.reference,
                label=args.label,
                metadata_directory=args.metadata_directory,
                progress=lambda row: print(json.dumps(row), flush=True),
            )
            print(json.dumps(value, ensure_ascii=False, indent=2))
            return 0
        if args.command.startswith("campaign-"):
            from .campaign.service import (
                comparison,
                export_comparison,
                import_run,
                save_campaign,
                write_new_json,
            )

            if args.command == "campaign-new":
                project = Campaign(campaign_id=args.id, label=args.label)
                write_new_json(args.output, project.model_dump(mode="json"))
                output = {"project": str(args.output.resolve())}
            else:
                project = Campaign.load(args.project)
                if args.command == "campaign-validate":
                    output = {
                        "campaign_sha256": project.fingerprint(),
                        "runs": {
                            r.run_id: project.context(r.run_id).notices() for r in project.runs
                        },
                    }
                elif args.command == "campaign-import":
                    manifest = import_run(project, args.run, args.output)
                    project = project.validated_replace(
                        runs=tuple(
                            r.validated_replace(
                                manifest_path=str(args.output.resolve()), result_path=None
                            )
                            if r.run_id == args.run
                            else r
                            for r in project.runs
                        )
                    )
                    save_campaign(project, args.project)
                    output = {
                        "manifest": str(args.output.resolve()),
                        "manifest_sha256": DatasetManifest.model_validate(manifest).fingerprint(),
                    }
                elif args.command == "campaign-compare":
                    output = comparison(project)
                    if args.output:
                        export_comparison(output, args.output)
                else:
                    from .campaign.psd import PsdSettings, export_studies, studies

                    settings = (
                        PsdSettings.read_json(args.settings) if args.settings else PsdSettings()
                    )
                    documents = studies(project, args.runs, settings)
                    output = {
                        "output": export_studies(documents, args.output),
                        "counts": {d["context"]["run_id"]: d["counts"] for d in documents},
                    }
            print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
            return 0
        if args.command == "run":
            if args.output is None:
                raise ValueError("--output is required")
            return run_command(spec_from_args(args), args.output)
        if args.command == "resume":
            from .jobs.pipeline import work_path
            from .jobs.spec import RunSpec

            return run_command(
                RunSpec.read_json(work_path(args.output) / "job.json"), args.output, resume=True
            )
        if args.command == "gui":
            from .gui.__main__ import launch_connected

            return launch_connected(args)
        if args.command == "export":
            from .reporting import export_result

            output = export_result(args.result, args.output)
        elif args.command == "verify-export":
            from .reporting import verify_export

            output = verify_export(args.output)
        elif args.command == "open":
            from .jobs.access import open_result

            value = open_result(args.output)
            result = value["result"]
            output = {
                "output": value["directory"],
                "status": result["status"],
                "execution_id": value["background"]["provenance"]["run_execution_id"],
                "candidate_count": result["candidate_count"],
                "cutflow": result["cutflow"],
                "exposure": result["exposure"],
                "backgrounds": result["backgrounds"],
                "notices": value["notices"],
                "scope": value["metadata"],
            }
        elif args.command == "detail":
            from .jobs.access import WaveformLinks, open_result, pair_details

            open_result(args.output)
            links = (
                WaveformLinks.read_json(args.waveforms).model_dump(mode="json")
                if args.waveforms
                else None
            )
            output = pair_details(args.output, args.pair_id, links=links)
            for card in output:
                samples = card["waveform"]
                card["waveform"] = (
                    samples.tolist() if samples is not None and args.include_samples else None
                )
                card["waveform_shape"] = list(samples.shape) if samples is not None else None
        elif args.command == "schema":
            output = SCHEMAS[args.name].model_json_schema()
        elif args.command == "validate-config":
            config = AnalysisConfig.read_json(args.path)
            if args.manifest:
                validate_config_for_manifest(config, DatasetManifest.read_json(args.manifest))
            output = {"config_hash": config.fingerprint(), "config": config.model_dump(mode="json")}
        else:
            manifest = DatasetManifest.read_json(args.path)
            if args.analysis_ready:
                manifest.require_analysis_ready()
            output = {
                "manifest_hash": manifest.fingerprint(),
                "manifest": manifest.model_dump(mode="json"),
            }
        print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, LookupError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
