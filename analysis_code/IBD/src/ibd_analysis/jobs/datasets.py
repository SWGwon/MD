"""Dataset-independent discovery and preparation for the GUI's new-analysis flow."""

import glob
import re
import uuid
from datetime import datetime
from pathlib import Path

import uproot

from ibd_analysis.background import BackgroundConfig
from ibd_analysis.contracts import AnalysisConfig
from ibd_analysis.contracts.pulse import PsdSelection
from ibd_analysis.features import AcquisitionSettings
from ibd_analysis.io.cache import atomic_json, stat_signature
from ibd_analysis.io.manifest import ManifestBuilder, ManifestBuildError
from ibd_analysis.io.root_metadata import latest_tree, read_metadata

from .spec import RunSpec
from .storage import transaction
from .truck import truck_profile, waveform_profile


def discover(inputs, *, recursive=True):
    paths = set()
    for value in inputs:
        path = Path(value).expanduser()
        candidates = [path] if path.exists() else [Path(p) for p in glob.glob(str(path))]
        if not candidates:
            raise ValueError(f"경로를 찾을 수 없습니다: {value}")
        for item in candidates:
            if item.is_dir():
                paths.update(
                    p.resolve()
                    for p in (item.rglob("*") if recursive else item.iterdir())
                    if p.is_file() and p.suffix.lower() == ".root"
                )
            elif item.is_file() and item.suffix.lower() == ".root":
                paths.add(item.resolve())
            else:
                raise ValueError(f"ROOT 파일 또는 데이터 폴더를 선택하세요: {item}")
    if not paths:
        raise ValueError(
            "ROOT 파일이 없습니다. 현재 DAQ의 phys_tree 및 CH0–3 파형을 가진 ROOT를 선택하세요."
        )
    return sorted(paths)


def inspect_input(path, metadata_directory=None):
    path = Path(path).resolve()
    row = dict(
        path=str(path),
        name=path.name,
        status="unavailable",
        reason="",
        entries=None,
        elapsed_s=None,
        start_unix=None,
        metadata_origin=None,
        signature=None,
    )
    try:
        before = stat_signature(path)
        with uproot.open(path, array_cache=None, object_cache=None) as root:
            tree, cycles = latest_tree(root)
            meta = read_metadata(
                root, sidecar_directory=[metadata_directory] if metadata_directory else []
            )
            run = meta["run_metadata"]
            row.update(
                entries=int(tree.num_entries),
                start_unix=run.get("acquisition_start_unix_time"),
                metadata_origin="외부 메타데이터" if "external_metadata" in meta else "ROOT 내장",
            )
            state = run.get("acquisition_status")
            if state is not None and state != "completed":
                raise ValueError(f"수집 미완료: {state}")
            if run.get("raw_output_finalized") is False:
                raise ValueError("원시 파일 저장이 아직 완료되지 않았습니다")
            if "recorded_events" in run and run["recorded_events"] != tree.num_entries:
                raise ValueError(
                    "기록 수와 ROOT entry 수가 다릅니다: 변환/저장이 완료됐는지 확인하세요"
                )
            if not all(f"Waveform_CH{ch}" in tree for ch in range(4)):
                raise ValueError(
                    "CH0–3 원시 파형이 필요합니다. scalar 전하 합으로 대체하지 않습니다"
                )
            acq = AcquisitionSettings.from_metadata(
                parameters=meta["parameters"], strings=meta["strings"], hardware=run["hardware"]
            )
            if acq.polarity != ("falling",) * 4 or acq.adc_bits != 14:
                raise ValueError("현재 파형 분석은 2 ns, 14-bit 음의 펄스 형식을 지원합니다")
            first = int(tree["SyncTime_TTT"].array(entry_stop=1, library="np")[0])
            last = int(
                tree["SyncTime_TTT"].array(entry_start=tree.num_entries - 1, library="np")[0]
            )
            row["elapsed_s"] = (last - first) * 8e-9 if last >= first else None
            row["metadata_directory"] = (
                str(Path(meta["external_metadata"]["metadata_path"]).parent)
                if "external_metadata" in meta
                else None
            )
            row["tree_cycle"] = cycles[-1]
            row["detector"] = (
                f"{run['hardware'].get('model', 'DAQ')} / "
                f"{run['hardware'].get('serial_number', '?')}"
            )
        if before != stat_signature(path):
            raise ValueError("확인 도중 파일이 변경됐습니다. 수집 완료 후 새로고침하세요")
        row.update(
            status="ready",
            reason="분석 가능" if state else "분석 가능 · 수집 종료 상태 미기록",
            signature=before,
        )
    except (ValueError, OSError, KeyError, TypeError) as error:
        row["reason"] = str(error)
    return row


def scan_inputs(inputs, *, recursive=True, metadata_directory=None):
    return {
        "rows": [
            inspect_input(p, metadata_directory) for p in discover(inputs, recursive=recursive)
        ],
        "inputs": list(map(str, inputs)),
        "recursive": recursive,
        "metadata_directory": str(metadata_directory) if metadata_directory else None,
        "verification": (
            "metadata preflight; full SHA and stream timing are checked before analysis"
        ),
    }


def profile_for_request(request):
    mode = request.get("profile_mode", "generic")
    if mode == "profile":
        return AnalysisConfig.read_json(request["profile_path"])
    if mode == "generic":
        config = waveform_profile()
    elif mode in ("gamma", "gamma_score"):
        config = truck_profile(mode=mode, isolated=request.get("isolated", False))
    elif mode == "custom_reference":
        model = PsdSelection.read_json(request["reference_path"])
        config = waveform_profile().validated_replace(psd=model, psd_enabled=True)
    else:
        raise ValueError("알 수 없는 분석 방식")
    cuts = request.get("cuts", {})
    changes = {}
    for role in ("prompt", "delayed"):
        changes[role] = getattr(config, role).validated_replace(
            low=cuts.get(role + "_low", getattr(config, role).low),
            high=cuts.get(role + "_high", getattr(config, role).high),
        )
    for key in ("dt_min_ns", "dt_max_ns"):
        if key in cuts:
            changes[key] = cuts[key]
    changes["veto"] = config.veto.validated_replace(
        ch2_threshold_adc=cuts.get("ch2_threshold_adc", config.veto.ch2_threshold_adc),
        ch3_threshold_adc=cuts.get("ch3_threshold_adc", config.veto.ch3_threshold_adc),
        pre_ns=cuts.get("veto_pre_ns", config.veto.pre_ns),
        post_ns=cuts.get("veto_post_ns", config.veto.post_ns),
    )
    if request.get("isolated"):
        changes.update(
            final_selection="isolated",
            multiplicity=config.multiplicity.validated_replace(
                max_extra_events=0, shared_event_policy="reject"
            ),
        )
    return config.validated_replace(**changes)


def prepare_analysis(request):
    """Freeze the checked file selection; never inherit a previously opened job."""
    selected = request["selected"]
    if not selected:
        raise ValueError("분석할 파일을 선택하세요")
    config = profile_for_request(request)
    current = []
    for item in selected:
        row = inspect_input(item["path"], request.get("metadata_directory"))
        if row["status"] != "ready":
            raise ValueError(f"{row['name']}: {row['reason']}")
        if row["signature"] != item["signature"]:
            raise ValueError(f"선택 후 파일이 변경됐습니다. 새로고침하세요: {row['name']}")
        current.append(row)
    current.sort(key=lambda r: (r["start_unix"] is None, r["start_unix"] or 0, r["path"]))
    paths = [r["path"] for r in current]
    if len(set(paths)) != len(paths):
        raise ValueError("중복 입력 파일")
    sidecars = {r["path"]: r.get("metadata_directory") for r in current}
    builder = ManifestBuilder()
    try:
        manifest = builder.build(
            paths,
            dataset_label=request.get("label") or "truck",
            parts={p: i + 1 for i, p in enumerate(paths)},
            sidecar_directory=sidecars,
        )
    except ManifestBuildError as error:
        details = "; ".join(
            f"{Path(r['path']).name if r['path'] else ''}: {r['message']}"
            for r in error.report["errors"][:5]
        )
        raise ValueError(details) from error
    root = Path(request["output_root"]).expanduser().resolve()
    slug = (
        re.sub(r"[^\w.-]+", "_", request.get("label") or "truck", flags=re.UNICODE)[:60].strip(".")
        or "truck"
    )
    workspace = root / f"{slug}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"
    background = BackgroundConfig()
    if min(background.shifts_ns) <= config.dt_max_ns:
        step = max(5_000_000, 2 * config.dt_max_ns)
        background = background.validated_replace(
            shifts_ns=tuple(step * i for i in (1, 2, 4, 10)),
            block_ns=max(background.block_ns, step * 10 * 20),
        )
    spec = RunSpec(
        manifest=manifest,
        config=config,
        parts=tuple(f.part for f in manifest.files),
        background=background,
        cache_directory=str(root / "cache"),
        calibration_base=str(Path(request["profile_path"]).resolve().parent)
        if request.get("profile_path")
        else str(workspace / "inputs"),
    )
    # Publish setup only after the complete manifest/spec passes validation.
    with transaction(workspace) as temp:
        inputs = temp / "inputs"
        inputs.mkdir()
        for name, value in (
            ("manifest", manifest.model_dump(mode="json")),
            ("config", config.model_dump(mode="json")),
            ("background", background.model_dump(mode="json")),
            ("inventory", builder.report),
            ("selection", request),
        ):
            atomic_json(inputs / (name + ".json"), value)
        atomic_json(inputs / "job.json", spec.model_dump(mode="json"))
    return dict(
        spec=spec.model_dump(mode="json"),
        output=str(workspace / "analysis"),
        workspace=str(workspace),
        records=sum(f.entry_count for f in manifest.files),
    )
