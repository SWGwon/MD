"""Campaign operations shared by the CLI and GUI workers."""

import csv
import json
from pathlib import Path

from ibd_analysis.contracts import DatasetManifest, content_hash
from ibd_analysis.io.cache import atomic_json
from ibd_analysis.io.manifest import ManifestBuilder

from .models import Campaign, manifest_context


def save_campaign(campaign, path):
    path = Path(path).resolve()
    if path.suffix.lower() != ".json":
        raise ValueError("campaign filename must end in .json")
    campaign = Campaign.model_validate(campaign).resolve_paths(path.parent)
    for run in campaign.runs:
        protected = [i.path for i in run.inputs] + [run.manifest_path]
        if any(p and path == Path(p).resolve() for p in protected):
            raise ValueError("campaign must not overwrite an input or manifest")
        if run.result_path and path.is_relative_to(Path(run.result_path).resolve()):
            raise ValueError("campaign must be saved outside immutable results")
    atomic_json(path, campaign.model_dump(mode="json"))
    return campaign


def write_new_json(path, value):
    path = Path(path)
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(data)
    return str(path.resolve())


def import_run(project, run_id, output=None):
    project = Campaign.model_validate(project)
    run = project.run(run_id)
    manifest = ManifestBuilder().build(
        [i.path for i in run.inputs],
        dataset_label=f"{project.campaign_id}/{run.run_id}",
        parts={i.path: i.part for i in run.inputs},
        measurement_context=project.context(run_id),
    )
    # Record ordering is supplied explicitly; the existing builder still checks
    # file integrity, embedded acquisition, wall-clock overlap and all time resets.
    payload = manifest.model_dump(mode="json")
    if output is not None:
        write_new_json(output, payload)
    return payload


def checked_manifest(project, run_id):
    project = Campaign.model_validate(project)
    run = project.run(run_id)
    if not run.manifest_path:
        raise ValueError("먼저 이 run의 ROOT를 검증·등록하세요.")
    manifest = DatasetManifest.read_json(run.manifest_path)
    if manifest_context(manifest) != project.context(run_id):
        raise ValueError("측정 조건이 등록 후 변경됐습니다. 새 manifest를 생성하세요.")
    expected = {(i.part, str(Path(i.path).resolve())) for i in run.inputs}
    actual = {(f.part, str(Path(f.input_fingerprint.path).resolve())) for f in manifest.files}
    if actual != expected:
        raise ValueError("manifest inputs differ from registered run")
    return manifest


def checked_result(project, run_id, result_path=None):
    from ibd_analysis.jobs.access import open_result

    project = Campaign.model_validate(project)
    registered = checked_manifest(project, run_id)
    path = result_path or project.run(run_id).result_path
    if not path:
        raise ValueError("완료 결과가 연결되지 않았습니다.")
    value = open_result(path)
    selected = DatasetManifest.model_validate(value["manifest"])
    context = manifest_context(selected)
    if context != project.context(run_id):
        raise ValueError("결과의 run·검출기·위치·조건이 현재 등록과 다릅니다.")
    # Comparisons use the whole run only. Preview/partial exports cannot masquerade
    # as another exposure of the same position.
    if value["result"]["status"] != "complete" or selected != registered:
        raise ValueError("거리 비교에는 이 run 전체의 완료 결과가 필요합니다.")
    return value


def comparison(project):
    project = Campaign.model_validate(project)
    rows, errors, used_sources = [], [], set()
    for run in project.runs:
        if not run.result_path:
            continue
        try:
            value = checked_result(project, run.run_id)
            file_ids = {f["file_id"] for f in value["manifest"]["files"]}
            if file_ids & used_sources:
                raise ValueError("same source data appears in multiple comparison runs")
            result = value["result"]
            cfg = result["config"]
            # A common cut signature is a display grouping, not proof of common
            # efficiency. Calibration identities are retained independently.
            cut_hash = content_hash(
                {k: v for k, v in cfg.items() if k not in ("profile_name", "notes", "calibrations")}
            )
            exposure = result["exposure"]
            count = result["candidate_count"]
            # candidate_count includes saved rejected pairs; accepted_count is
            # read from the same authoritative candidate database as the GUI.
            from contextlib import closing

            from ibd_analysis.jobs.rows import read_connection

            with closing(read_connection(Path(value["directory"]) / "candidates.sqlite")) as db:
                count = db.execute(
                    "SELECT count(*) FROM candidates WHERE selection_state = 'accepted'"
                ).fetchone()[0]
            seconds = exposure["analysis_exposure_s"]
            ctx = project.context(run.run_id)
            rows.append(
                {
                    "run_id": run.run_id,
                    "data_kind": value["manifest"]["kind"],
                    "result_kind": result["result_kind"],
                    "role": run.role,
                    "detector_id": ctx.detector.configuration_id,
                    "detector_sha256": ctx.detector.fingerprint(),
                    "position_id": ctx.position.position_id,
                    "distance_m": ctx.position.distance_m,
                    "distance_uncertainty_m": ctx.position.distance_uncertainty_m,
                    "reactor_power_mw": ctx.reactor_power_mw,
                    "accepted_candidates": count,
                    "elapsed_observed_s": exposure["elapsed_observed_s"],
                    "analysis_exposure_s": seconds,
                    "daq_live_time_s": exposure["daq_live_time_s"],
                    "candidate_rate_per_day": count * 86400 / seconds if seconds > 0 else None,
                    "cut_sha256": cut_hash,
                    "config_sha256": content_hash(cfg),
                    "calibration_sha256": [c["artifact_sha256"] for c in cfg["calibrations"]],
                    "result_directory": value["directory"],
                    "manifest_sha256": DatasetManifest.model_validate(
                        value["manifest"]
                    ).fingerprint(),
                    "notices": value["notices"],
                }
            )
            used_sources.update(file_ids)
        except (ValueError, OSError, LookupError) as exc:
            errors.append({"run_id": run.run_id, "error": str(exc)})
    return {
        "format": "ibd-campaign-comparison-1",
        "campaign_sha256": project.fingerprint(),
        "campaign_id": project.campaign_id,
        "rows": rows,
        "errors": errors,
        "definition": "accepted candidates / analysis_exposure_s * 86400; no DAQ correction",
        "notice": "후보율이며 IBD 신호율이 아닙니다. 배경·출력·효율 보정 및 통계오차는 "
        "적용하지 않았습니다. 다른 검출기/교정/cut의 점을 직접 비율로 해석하지 마세요.",
    }


def draw_comparison(figure, document):
    figure.clear()
    ax = figure.add_subplot(111)
    groups = {}
    for row in document["rows"]:
        if row["distance_m"] is None or row["candidate_rate_per_day"] is None:
            continue
        key = (row["detector_id"], row["role"], row["cut_sha256"][:8])
        if row.get("data_kind") == "synthetic":
            key = (*key, "SYNTHETIC")
        groups.setdefault(key, []).append(row)
    for key, rows in groups.items():
        ax.scatter(
            [r["distance_m"] for r in rows],
            [r["candidate_rate_per_day"] for r in rows],
            label=" / ".join(key),
        )
        for r in rows:
            if r["distance_uncertainty_m"] is not None:
                ax.errorbar(
                    r["distance_m"],
                    r["candidate_rate_per_day"],
                    xerr=r["distance_uncertainty_m"],
                    fmt="none",
                    color="gray",
                )
            ax.annotate(
                r["run_id"],
                (r["distance_m"], r["candidate_rate_per_day"]),
                xytext=(4, 4),
                textcoords="offset points",
                fontsize=8,
            )
    ax.set(
        xlabel="Distance [m]",
        ylabel="Candidates / analysis exposure [day]",
        title="Candidate rates (no background, power or efficiency correction)",
    )
    if groups:
        ax.legend(fontsize=8)
    else:
        ax.text(
            0.5,
            0.5,
            "No verified results with distance and positive exposure",
            ha="center",
            transform=ax.transAxes,
        )
    ax.grid(alpha=0.2)
    figure.tight_layout()


def export_comparison(document, directory):
    from matplotlib.figure import Figure

    directory = Path(directory)
    for row in document["rows"]:
        if directory.resolve().is_relative_to(Path(row["result_directory"]).resolve()):
            raise ValueError("comparison export must be outside immutable result directories")
    directory.mkdir(parents=True, exist_ok=False)
    write_new_json(directory / "comparison.json", document)
    rows = document["rows"]
    if rows:
        with (directory / "comparison.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, list) else v
                    for k, v in row.items()
                }
                for row in rows
            )
    figure = Figure(figsize=(10, 6))
    draw_comparison(figure, document)
    figure.savefig(directory / "comparison.png", dpi=150)
    figure.savefig(directory / "comparison.pdf")
    return str(directory.resolve())
