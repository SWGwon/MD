"""S06 Qt adapter. Workers compute; this module only delivers display payloads."""

import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from ibd_analysis.contracts import (
    AnalysisResult,
    DatasetManifest,
    EventFeatures,
    VetoTag,
    WaveformLookup,
)
from ibd_analysis.jobs.access import (
    WaveformLinks,
    chart_payload,
    event_detail,
    open_result,
    pair_details,
)
from ibd_analysis.jobs.pipeline import work_path
from ibd_analysis.jobs.rows import CandidateStore, prepare_query
from ibd_analysis.jobs.spec import RunSpec
from ibd_analysis.jobs.storage import read_json
from ibd_analysis.jobs.worker import JobHandle, ProcessTask

from .controller import GuiController
from .viewmodels import EventDetail, GuiSnapshot, JobView, PlotSeries, PlotView, PreviewScope


class EmptyRows:
    def row_count(self):
        return 0

    def get_rows(self, offset, limit):
        return ()

    def find_row(self, pair_id):
        return None


def scopes(spec):
    return tuple(
        PreviewScope(
            s.segment_id,
            0,
            s.elapsed_ns,
            "part 전체 source + 내부 halo/context · part 경계 연결 없음",
        )
        for s in spec.selected_manifest().segments
        if s.elapsed_ns
    )


def empty_snapshot(spec):
    manifest = spec.selected_manifest()
    synthetic = manifest.kind == "synthetic"
    result = AnalysisResult(
        result_kind="synthetic_fixture" if synthetic else "exploratory_candidates",
        result_label="synthetic development fixture" if synthetic else "prompt–delayed 후보",
        status="running",
        manifest_hash=manifest.fingerprint(),
        config_hash=spec.config.fingerprint(),
        config=spec.config,
        code_revision="pending",
        algorithm_versions={},
        candidate_count=0,
        capabilities=manifest.capabilities,
        warnings=("미실행 · 아직 분석 결과가 없습니다",),
    )
    return GuiSnapshot(
        manifest,
        result,
        EmptyRows(),
        scopes(spec),
        f"미실행 · 선택 part {list(spec.parts)} · {spec.mode} · 모든 source record 사용",
    )


def detail_view(value):
    return EventDetail(
        EventFeatures.model_validate(value["event"]),
        VetoTag.model_validate(value["tag"]),
        WaveformLookup.model_validate(value["lookup"]),
        value["waveform"],
    )


def load_display(directory, links=None):
    from ibd_analysis.reporting.diagnostics import build_plot_catalog

    value = open_result(directory)
    if not links and (Path(directory) / "waveform_links.json").exists():
        links = WaveformLinks.read_json(Path(directory) / "waveform_links.json").model_dump(
            mode="json"
        )
    value["charts"] = chart_payload(directory)
    value["analysis_plots"] = build_plot_catalog(directory, value)
    value["diagnostics"] = []
    if links:
        selected_files = {f["file_id"] for f in value["manifest"]["files"]}
        for binding in WaveformLinks.model_validate(links).caches[:8]:
            if binding.source.file_id not in selected_files:
                continue
            try:
                value["diagnostics"].append(
                    event_detail(value["spec"], binding.source, links=links)
                )
            except (ValueError, OSError) as exc:
                value["notices"].append(f"linked diagnostic detail unavailable: {exc}")
    return value


def display_snapshot(value):
    spec = RunSpec.model_validate(value["spec"])
    result = AnalysisResult.model_validate(value["result"])
    rows = CandidateStore(Path(value["directory"]) / "candidates.sqlite", result.candidate_count)
    chart = value["charts"]
    plots = (
        PlotView(
            "Accepted forward Δt",
            "Δt [μs]",
            "Pairs",
            (PlotSeries("선택 후보", tuple(chart["dt_x"]), tuple(chart["dt_y"])),),
            "후보 표 기준; 배경 대조 표본은 block 경계에서 다를 수 있음",
        ),
    )
    blocks = chart["blocks"]
    dq = (
        PlotView(
            "관측된 채널별 기록 수 (block별)",
            "Block index",
            "Recorded signals",
            tuple(
                PlotSeries(
                    f"ch{ch}",
                    tuple(range(len(blocks))),
                    tuple(b[f"ch{ch}_signal_count"] for b in blocks),
                )
                for ch in (2, 3)
            ),
            "서로 다른 part를 시간 연속으로 연결하지 않음; block별 관측 수",
        ),
    )
    provenance = (
        f"{spec.mode} · 선택 part {list(spec.parts)} · "
        f"전체 dataset: {value['metadata']['full_dataset']} · "
        "모든 source record / part 내부 context\n"
        f"실행 {spec.identity()}\n결과 {value['directory']}\n" + "\n".join(value["notices"])
    )
    return GuiSnapshot(
        DatasetManifest.model_validate(value["manifest"]),
        result,
        rows,
        scopes(spec),
        provenance,
        plots,
        dq,
        tuple(detail_view(v) for v in value["diagnostics"]),
        background_details=value["background"],
        analysis_plots=value.get("analysis_plots"),
    )


class ConnectedController(GuiController):
    new_dataset_requested = Signal()

    def __init__(self, spec, output, *, links=None):
        super().__init__(empty_snapshot(spec), connected=True, query_enabled=True)
        self.spec, self.output, self.result_directory = spec, Path(output), None
        self.result_spec = None
        self._checkpoint_identity = spec.identity()
        self.reopen_token = 0
        self.links = WaveformLinks.model_validate(links).model_dump(mode="json") if links else None
        self.task = None
        self.requests = []
        self.temporary = tempfile.TemporaryDirectory(prefix="ibd-gui-")
        self.query_serial = 0
        self.closed = False
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.action_requested.connect(self.action)
        self.detail_requested.connect(self.detail)
        self.query_requested.connect(self.query_rows)
        self.set_job(
            JobView(
                state="idle",
                stage="ready",
                message="선택 범위와 명시된 config로 실행할 준비가 되었습니다.",
            )
        )
        checkpoint = work_path(self.output) / "state.json"
        if checkpoint.exists():
            state = read_json(checkpoint)
            state = {k: v for k, v in state.items() if k in JobView.__dataclass_fields__}
            if state["state"] in ("running", "cancelling", "complete"):
                state.update(state="failed", message="미완료 작업 발견 · checkpoint 재개 가능")
            self.set_job(JobView(**state))

    def submit(self, function, callback, *args, failure=None, category=None, **kwargs):
        if category:
            for request in self.requests.copy():
                if getattr(request[0], "category", None) == category:
                    request[0].close(timeout=0)
                    self.requests.remove(request)
        task = ProcessTask(function, *args, **kwargs)
        task.category = category
        self.requests.append((task, callback, failure))

    def start(self, *, mode=None, resume=False):
        if not resume and not self.can_run:
            return
        if self.task is not None:
            return
        if resume:
            if self.spec.config.fingerprint() != self.draft.fingerprint():
                raise ValueError("checkpoint config differs from editor")
        else:
            from ibd_analysis.jobs.spec import code_snapshot

            # Starting a new analysis after opening an older result uses this
            # installation. Resume continues to require its exact saved code.
            self.spec = self.spec.validated_replace(
                config=self.draft, mode=mode or self.spec.mode, code=code_snapshot()
            )
            if self.output.exists() or self.output.with_name(self.output.name + ".work").exists():
                self.output = self.output.with_name(self.output.name + "_" + str(time.time_ns()))
        self.task = JobHandle(self.spec, self.output, resume=resume)
        self._checkpoint_identity = self.spec.identity()
        self.set_job(
            JobView(
                state="running",
                stage="starting",
                config_hash=self.spec.config.fingerprint(),
                message=f"worker process · {self.spec.mode} · part {list(self.spec.parts)}",
                output_path=str(self.output),
            )
        )

    def reopen(self, path, *, adopt=False):
        self.reopen_token += 1
        token = self.reopen_token
        self.set_job(
            JobView(
                state="running",
                stage="reopen",
                message="manifest / config / stages / artifact checksum 검사 중",
            )
        )
        self.submit(
            load_display,
            lambda value: self.deliver_snapshot(value, token=token, adopt=adopt),
            str(path),
            self.links,
            category="reopen",
            failure=lambda msg: self.set_job(JobView(state="failed", stage="reopen", message=msg)),
        )

    def deliver_snapshot(self, value, *, token=None, adopt=False):
        if token is not None and token != self.reopen_token:
            return
        draft, error = self.draft, self.draft_error
        self.snapshot = display_snapshot(value)
        self.result_directory = Path(value["directory"])
        self.rows = self.snapshot.rows
        self.selected_pair = None
        self.detail_token += 1
        self.query_token += 1
        self.result_spec = RunSpec.model_validate(value["spec"])
        if adopt:
            self.spec = self.result_spec
            self.draft, self.draft_error = self.spec.config, None
        else:
            self.draft, self.draft_error = draft, error
        self.snapshot_changed.emit(self.snapshot)
        self.set_job(
            JobView(
                state="complete",
                stage="complete",
                completed=1,
                total=1,
                config_hash=self.snapshot.result.config_hash,
                message="검증된 저장 결과 · " + self.result_spec.mode,
                output_path=str(self.result_directory),
            )
        )

    def detail(self, token, pair):
        if self.result_directory is None:
            return
        self.submit(
            pair_details,
            lambda values: self.deliver_details(token, *map(detail_view, values)),
            str(self.result_directory),
            pair.pair_id,
            links=self.links,
            category="detail",
            failure=lambda msg: self.fail_details(token, msg),
        )

    def export(self, path):
        from ibd_analysis.reporting import export_result

        if self.result_directory is None or self.job.state in ("running", "cancelling"):
            raise ValueError("완료 결과를 연 후 export할 수 있습니다")
        config_hash = self.snapshot.result.config_hash
        self.set_job(
            JobView(
                state="running",
                stage="export",
                config_hash=config_hash,
                message="저장된 전체 후보·config export 및 전체 행 검증 중",
            )
        )
        self.submit(
            export_result,
            lambda value: self.set_job(
                JobView(
                    state="complete",
                    stage="export",
                    completed=1,
                    total=1,
                    config_hash=config_hash,
                    message="Export 검증 완료 · " + value["report"],
                    output_path=value["directory"],
                )
            ),
            str(self.result_directory),
            str(path),
            category="export",
            failure=lambda msg: self.set_job(JobView(state="failed", stage="export", message=msg)),
        )

    def query_rows(self, token, query):
        if self.result_directory is None:
            return
        self.query_serial += 1
        output = Path(self.temporary.name) / f"query-{self.query_serial}.sqlite"
        self.submit(
            prepare_query,
            lambda value: self.deliver_rows(
                token, CandidateStore(value["database"], value["count"], value["ordering"])
            ),
            str(self.result_directory / "candidates.sqlite"),
            str(output),
            asdict(query),
            category="query",
            failure=lambda msg: self.details_failed.emit(msg),
        )

    def action(self, action, config):
        try:
            if action in (
                "open_dataset",
                "reopen",
                "scope",
                "settings",
                "export",
            ) and self.job.state in (
                "running",
                "cancelling",
            ):
                self.details_failed.emit("작업 종료 후 dataset/범위/sidecar를 변경할 수 있습니다")
                return
            if action == "cancel":
                if self.task:
                    self.task.cancel()
                    self.set_job(
                        JobView(
                            **{
                                **asdict(self.job),
                                "state": "cancelling",
                                "message": "취소 요청됨 · 진행 중 단계 폐기 / 확정 checkpoint 유지",
                            }
                        )
                    )
            elif action == "resume":
                self.start(resume=True)
            elif action in ("full", "preview"):
                self.start(mode=action)
            elif action == "reopen":
                path = QFileDialog.getExistingDirectory(None, "완료 결과 디렉터리")
                if path:
                    self.reopen(path, adopt=True)
            elif action == "export":
                path, _ = QFileDialog.getSaveFileName(
                    None, "새 export 폴더 이름 (표시 결과 전체, 검색/편집 설정 제외)", "ibd-export"
                )
                if path:
                    self.export(path)
            elif action == "link_raw":
                path, _ = QFileDialog.getOpenFileName(
                    None, "검증할 RAW/cache binding JSON", "", "JSON (*.json)"
                )
                if path:
                    self.links = WaveformLinks.read_json(path).model_dump(mode="json")
                    from ibd_analysis.contracts import ArtifactRef
                    from ibd_analysis.io.cache import sha256_file

                    self.spec = self.spec.validated_replace(
                        waveform_links=ArtifactRef(
                            path=str(Path(path).resolve()), sha256=sha256_file(path), format="json"
                        )
                    )
                    self.draft_changed.emit()
                    if self.selected_pair:
                        self.select_pair(self.selected_pair)
            elif action == "open_dataset":
                self.new_dataset_requested.emit()
            elif action == "scope":
                text, ok = QInputDialog.getText(
                    None,
                    "분석 범위",
                    "part 번호 (쉼표 구분, part 전체와 내부 halo)",
                    text=",".join(map(str, self.spec.parts)),
                )
                if ok:
                    self.spec = self.spec.validated_replace(
                        parts=tuple(int(v.strip()) for v in text.split(","))
                    )
                    self.mark_scope()
            elif action == "settings":
                path, _ = QFileDialog.getOpenFileName(
                    None,
                    "실행 설정 JSON (feature/background/seed/교정/범위)",
                    "",
                    "JSON (*.json)",
                )
                if path:
                    candidate = RunSpec.read_json(path)
                    self.spec = candidate
                    self.draft, self.draft_error = candidate.config, None
                    self.draft_changed.emit()
        except (ValueError, OSError) as exc:
            self.set_job(JobView(state="failed", stage=action, message=str(exc)))

    def mark_scope(self):
        self.draft_changed.emit()

    @property
    def resume_dependencies_match(self):
        return self.spec.identity() == self._checkpoint_identity

    @property
    def dirty(self):
        return super().dirty or (
            self.result_spec is not None and self.spec.identity() != self.result_spec.identity()
        )

    def poll(self):
        if self.closed:
            return
        if self.task is not None:
            for value in self.task.poll():
                fields = {k: v for k, v in value.items() if k in JobView.__dataclass_fields__}
                if self.job.state == "cancelling" and fields.get("state") == "running":
                    fields["state"] = "cancelling"
                self.set_job(JobView(**fields))
                if value.get("terminal"):
                    task, self.task = self.task, None
                    task.close(timeout=0.2)
                    if value["state"] == "complete":
                        self.reopen(self.output)
                    break
        for request in self.requests.copy():
            task, callback, failure = request
            for value in task.poll():
                if value.get("terminal"):
                    self.requests.remove(request)
                    task.close()
                    try:
                        if value["state"] == "complete":
                            callback(value["value"])
                        elif failure:
                            failure(value["message"])
                        else:
                            self.details_failed.emit(value["message"])
                    except Exception as exc:
                        self.set_job(JobView(state="failed", stage="delivery", message=str(exc)))
                    break

    def close(self):
        self.closed = True
        self.timer.stop()
        if self.task:
            self.task.close()
            self.task = None
        for task, _, _ in self.requests:
            task.close()
        self.requests.clear()
        self.temporary.cleanup()


class Desktop:
    def __init__(self, controller):
        self.controller = controller
        self.window = None
        self.start_windows = []
        controller.new_dataset_requested.connect(self.new_dataset)
        controller.snapshot_changed.connect(self.show_snapshot)
        self.show_snapshot(controller.snapshot)
        QApplication.instance().aboutToQuit.connect(controller.close)

    def new_dataset(self):
        from .start import StartWindow

        window = StartWindow()
        self.start_windows.append(window)
        window.show()

    def show_snapshot(self, snapshot):
        from .window import MainWindow

        previous = self.window
        self.window = MainWindow(self.controller)
        self.window.show()
        if previous:
            previous.hide()
            previous.deleteLater()
