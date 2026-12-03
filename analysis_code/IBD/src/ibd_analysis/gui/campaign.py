"""Field registration, verified result comparison and source waveform workspace."""

from datetime import datetime
from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ibd_analysis.campaign.models import (
    CalibrationBinding,
    Campaign,
    DetectorConfiguration,
    Position,
    Run,
    RunInput,
    manifest_context,
)
from ibd_analysis.campaign.psd import PsdSettings, draw_studies, export_studies, studies
from ibd_analysis.campaign.service import (
    checked_manifest,
    checked_result,
    comparison,
    draw_comparison,
    export_comparison,
    import_run,
    save_campaign,
)

from .viewmodels import JobView
from .widgets import label, readonly_text

ROLES = [
    ("원자로 ON", "reactor_on"),
    ("원자로 OFF", "reactor_off"),
    ("선원", "source"),
    ("선원 제거 배경", "source_background"),
    ("환경 배경", "background"),
    ("시운전", "commissioning"),
]
BASES = [("미확정", "unknown"), ("질량 %", "mass"), ("부피 %", "volume")]


def quantity(value, unit):
    return "미확정" if value is None else f"{value:g}{unit}"


def psd_summary(document):
    counts = document["counts"]
    total, valid = len(document["rows"]), counts.get("valid", 0)
    lines = [
        f"{document['context']['run_id']} · 검사 {total:,}개 · "
        f"양 채널 적분 가능 {valid:,}개 · 제외 {total - valid:,}개"
    ]
    reasons = {
        "adc_rail_or_out_of_range": "ADC 포화/범위 초과",
        "truncated_or_baseline_overlap": "적분 구간 잘림/겹침",
        "below_height_or_snr": "신호 높이/잡음 기준 미달",
        "nonpositive_total_charge": "전체 전하 0 이하",
        "unobserved": "채널 미기록",
        "missing_or_short_waveform": "파형 없음/길이 부족",
        "nonfinite_waveform": "비정상 파형값",
    }
    for ch in (0, 1):
        detail = [
            f"{name} {counts[f'ch{ch}:{key}']:,}개"
            for key, name in reasons.items()
            if counts.get(f"ch{ch}:{key}", 0)
        ]
        if detail:
            lines.append(f"ch{ch}: " + " · ".join(detail))
    return "\n".join(lines) + "\n" + document["notice"]


DETECTOR_FIELDS = [
    ("configuration_id", "구성 ID (영문·숫자·._-)", str),
    ("label", "표시 이름", str),
    ("gd_percent", "Gd 농도 [%]", float),
    ("gd_basis", "Gd 농도 기준", BASES),
    ("gd_definition", "Gd 정의 (예: 원소 Gd 질량)", str),
    ("din_percent", "DIN 혼합비 [%] · 미사용은 0", float),
    ("din_basis", "DIN 혼합비 기준", BASES),
    ("ls_batch", "액체 배치/제조 번호", str),
    ("fill_litres", "충전 부피 [L]", float),
    ("fill_mass_kg", "충전 질량 [kg]", float),
    ("hdpe_mm", "HDPE 두께 [mm]", float),
    ("lead_mm", "납 두께 [mm]", float),
    ("main_hv_ch0_v", "ch0 HV 크기 [V]", float),
    ("main_hv_ch1_v", "ch1 HV 크기 [V]", float),
    ("veto_placement", "veto 배치", str),
    ("geometry_reference", "geometry 파일/버전", str),
    ("notes", "기타 조성·광학 결합·변경 내용", str),
]
POSITION_FIELDS = [
    ("position_id", "위치 ID (영문·숫자·._-)", str),
    ("label", "표시 이름", str),
    ("distance_m", "거리 [m]", float),
    ("distance_uncertainty_m", "거리 불확실성 [m]", float),
    ("distance_reference", "거리 기준점 (예: 노심 중심–검출기 중심)", str),
    ("orientation", "검출기 방향", str),
    ("shielding_environment", "주변 벽·차폐·천장 조건", str),
    ("notes", "메모", str),
]


class FormDialog(QDialog):
    def __init__(self, title, model, fields, values=None, *, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(660, 680)
        self.model, self.fields, self.values = model, fields, values or {}
        outer = QVBoxLayout(self)
        content = QWidget()
        self.layout = QVBoxLayout(content)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        self.layout.addWidget(
            label("빈 수치는 미확정으로 저장됩니다. 추정값을 자동 입력하지 않습니다.")
        )
        form = QFormLayout()
        self.editors = {}
        for key, caption, kind in fields:
            value = self.values.get(key)
            if isinstance(kind, list):
                editor = QComboBox()
                for text, code in kind:
                    editor.addItem(text, code)
                if value is not None:
                    editor.setCurrentIndex(editor.findData(value))
            else:
                editor = QLineEdit("" if value is None else str(value))
            self.editors[key] = editor
            form.addRow(caption, editor)
        self.layout.addLayout(form)
        self.error = label()
        self.error.setStyleSheet("color: #98422e")
        outer.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def payload(self):
        result = dict(self.values)
        for key, _, kind in self.fields:
            editor = self.editors[key]
            if isinstance(kind, list):
                value = editor.currentData()
            else:
                text = editor.text().strip()
                value = kind(text) if text else ("" if key == "notes" else None)
            result[key] = value
        return result

    def accept(self):
        try:
            self.result_model = self.model.model_validate(self.payload())
        except (ValueError, TypeError) as exc:
            self.error.setText(str(exc))
            return
        super().accept()


class RunDialog(FormDialog):
    def __init__(self, project, run=None, parent=None):
        values = run.model_dump(mode="json") if run else {}
        fields = [
            ("run_id", "Run ID (영문·숫자·._-)", str),
            (
                "detector_configuration_id",
                "검출기 구성",
                [(d.label, d.configuration_id) for d in project.detectors],
            ),
            ("position_id", "측정 위치", [(p.label, p.position_id) for p in project.positions]),
            ("role", "측정 종류", ROLES),
            ("reactor_power_mw", "원자로 열출력 [MW]", float),
            ("reactor_log", "원자로 출력 로그 경로", str),
            ("started_at", "시작 시각 (선택: 2026-09-15T10:00:00+09:00)", str),
            ("ended_at", "종료 시각 (시간대 포함)", str),
            ("temperature_c", "액체 온도 [°C]", float),
            ("source_name", "선원 이름 (선원 run만 입력)", str),
            ("source_position", "선원 위치·배치 (선원 run만 입력)", str),
            ("notes", "HV·DAQ 변경, 측정 메모", str),
        ]
        super().__init__("측정 run 등록 / 편집", Run, fields, values, parent=parent)
        self.files = QTableWidget(0, 2)
        self.files.setHorizontalHeaderLabels(["Part 순서", "ROOT 파일"])
        self.files.setColumnWidth(1, 450)
        self.files.setMinimumHeight(150)
        for item in run.inputs if run else ():
            self.add_file(item.path, item.part)
        choose = QPushButton("ROOT 파일 선택 · 여러 파일이면 시간 순서로 part 번호 지정")
        choose.clicked.connect(self.choose_files)
        self.layout.insertWidget(2, choose)
        self.layout.insertWidget(3, self.files)
        self.resize(800, 700)

    def add_file(self, path, part):
        row = self.files.rowCount()
        self.files.insertRow(row)
        self.files.setItem(row, 0, QTableWidgetItem(str(part)))
        item = QTableWidgetItem(str(Path(path).resolve()))
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.files.setItem(row, 1, item)

    def choose_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "동일 run의 ROOT 파일", "", "ROOT (*.root)")
        if paths:
            self.files.setRowCount(0)
            for part, path in enumerate(paths, 1):
                self.add_file(path, part)

    def payload(self):
        result = super().payload()
        result["inputs"] = [
            RunInput(part=int(self.files.item(row, 0).text()), path=self.files.item(row, 1).text())
            for row in range(self.files.rowCount())
        ]
        return result


class CampaignPanel(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.project = getattr(controller, "campaign_project", None)
        self.path = getattr(controller, "campaign_path", None)
        self.documents = []
        self.comparison_document = None
        self.busy = False
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                "검출기 구성 → 위치 → run 순서로 등록하세요. "
                "조성·HV·광학 조건이 바뀌면 새 구성 ID를 "
                "만드세요. 원자료와 기존 분석 결과는 수정하지 않습니다. "
                "main ch0/1 · veto ch2 OR ch3."
            )
        )
        self.status = label()
        layout.addWidget(self.status)
        self.content = QWidget()
        body = QVBoxLayout(self.content)
        toolbar = QHBoxLayout()
        for caption, action in (
            ("새 측정 프로젝트", self.new_project),
            ("프로젝트 열기", self.open_project),
            ("프로젝트 저장 / 다른 이름", self.save_project),
        ):
            button = QPushButton(caption)
            button.clicked.connect(action)
            toolbar.addWidget(button)
        body.addLayout(toolbar)
        self.pages = QTabWidget()
        body.addWidget(self.pages)
        registration = QWidget()
        reg = QVBoxLayout(registration)
        self.detectors = QComboBox()
        self.positions = QComboBox()
        for name, combo, collection in (
            ("검출기 구성", self.detectors, "detectors"),
            ("측정 위치", self.positions, "positions"),
        ):
            row = QHBoxLayout()
            row.addWidget(label(name))
            row.addWidget(combo, 1)
            for caption, edit in (("추가", False), ("편집", True)):
                button = QPushButton(caption)
                button.clicked.connect(
                    lambda checked=False, c=collection, e=edit: self.edit_entity(c, e)
                )
                row.addWidget(button)
            reg.addLayout(row)
        row = QHBoxLayout()
        self.runs = QComboBox()
        row.addWidget(self.runs, 1)
        for caption, action in (
            ("Run 추가", lambda: self.edit_run(False)),
            ("Run 편집", lambda: self.edit_run(True)),
        ):
            button = QPushButton(caption)
            button.clicked.connect(action)
            row.addWidget(button)
        reg.addLayout(row)
        self.details = readonly_text("")
        self.details.setMinimumHeight(230)
        reg.addWidget(self.details)
        row = QHBoxLayout()
        for caption, action in (
            ("ROOT 검증·등록", self.import_selected),
            ("이 run 분석 준비", self.prepare_analysis),
            ("완료 결과 연결", self.attach_result),
            ("교정 적용 조건 등록", self.bind_calibration),
        ):
            button = QPushButton(caption)
            button.clicked.connect(action)
            row.addWidget(button)
        reg.addLayout(row)
        self.pages.addTab(registration, "측정 등록")
        self._comparison_page()
        self._psd_page()
        layout.addWidget(self.content)
        self.cancel_button = QPushButton("측정 도구 작업 취소")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)
        layout.addWidget(self.cancel_button)
        self.runs.currentIndexChanged.connect(self.show_run)
        self.refresh()

    def refresh(self, selected=None):
        self.controller.campaign_project = self.project
        self.controller.campaign_path = self.path
        current = selected or self.runs.currentData()
        for combo in (self.detectors, self.positions, self.runs, self.psd_other):
            combo.clear()
        self.psd_other.addItem("비교 없음", None)
        if self.project:
            for d in self.project.detectors:
                self.detectors.addItem(f"{d.configuration_id} · {d.label}", d.configuration_id)
            for p in self.project.positions:
                self.positions.addItem(f"{p.position_id} · {p.label}", p.position_id)
            for run in self.project.runs:
                self.runs.addItem(f"{run.run_id} · {run.role}", run.run_id)
                self.psd_other.addItem(run.run_id, run.run_id)
            if current:
                self.runs.setCurrentIndex(max(0, self.runs.findData(current)))
            self.status.setText(
                f"{self.project.label} · {len(self.project.runs)} runs\n"
                f"저장 경로: {self.path or '미저장'} · 변경 후 프로젝트를 저장하세요."
            )
        else:
            self.status.setText(
                "등록된 측정 프로젝트가 없습니다. 새 프로젝트를 만들거나 JSON을 여세요."
            )
        # Changing registration invalidates any displayed derived documents.
        self.documents, self.comparison_document = [], None
        draw_comparison(self.comparison_figure, {"rows": []})
        self.comparison_canvas.draw_idle()
        self.comparison_info.setPlainText("")
        self.psd_figure.clear()
        self.psd_canvas.draw_idle()
        self.psd_info.setPlainText("")
        self.show_run()

    def show_run(self):
        run_id = self.runs.currentData()
        if not self.project or not run_id:
            self.details.setPlainText("")
            return
        context = self.project.context(run_id)
        run = self.project.run(run_id)
        self.details.setPlainText(
            f"{run.run_id} / {run.role}\n"
            f"검출기 {context.detector.configuration_id} · "
            f"Gd {quantity(context.detector.gd_percent, '%')} "
            f"({dict((v, k) for k, v in BASES)[context.detector.gd_basis]}) · "
            f"DIN {quantity(context.detector.din_percent, '%')} "
            f"({dict((v, k) for k, v in BASES)[context.detector.din_basis]})\n"
            f"위치 {context.position.label} · 거리 {quantity(context.position.distance_m, ' m')}\n"
            f"선원 {run.source_name or '없음'} · 배치 {run.source_position or '해당 없음'}\n"
            f"Manifest: {run.manifest_path or '미등록'}\n결과: {run.result_path or '미연결'}\n\n"
            + "\n".join(context.notices())
            + "\n\n"
            + "\n".join(f"part {i.part}: {i.path}" for i in run.inputs)
        )

    def set_project(self, project, selected=None):
        self.project = Campaign.model_validate(project)
        self.refresh(selected)

    def new_project(self):
        dialog = FormDialog(
            "새 측정 프로젝트",
            Campaign,
            [("campaign_id", "프로젝트 ID (영문·숫자·._-)", str), ("label", "이름", str)],
            parent=self,
        )
        if dialog.exec():
            self.path = None
            self.set_project(dialog.result_model)

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "측정 프로젝트", "", "JSON (*.json)")
        if path:
            try:
                project = Campaign.load(path)
                self.path = path
                self.set_project(project)
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))

    def save_project(self):
        if self.project is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "측정 프로젝트 저장", str(self.path or "campaign.json"), "JSON (*.json)"
        )
        if path:
            try:
                project = save_campaign(self.project, path)
                self.path = str(Path(path).resolve())
                self.set_project(project, self.runs.currentData())
                self.status.setText(f"프로젝트 저장 완료: {self.path}")
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))

    def edit_entity(self, collection, edit):
        if self.project is None:
            self.status.setText("먼저 측정 프로젝트를 만드세요.")
            return
        detector = collection == "detectors"
        combo = self.detectors if detector else self.positions
        key = "configuration_id" if detector else "position_id"
        items = list(getattr(self.project, collection))
        existing = (
            next((x for x in items if getattr(x, key) == combo.currentData()), None)
            if edit
            else None
        )
        if edit and existing is None:
            return
        dialog = FormDialog(
            "검출기 구성" if detector else "측정 위치",
            DetectorConfiguration if detector else Position,
            DETECTOR_FIELDS if detector else POSITION_FIELDS,
            existing.model_dump(mode="json") if existing else None,
            parent=self,
        )
        if existing:
            dialog.editors[key].setReadOnly(True)
        if dialog.exec():
            try:
                items = [x for x in items if x != existing] + [dialog.result_model]
                self.set_project(self.project.validated_replace(**{collection: tuple(items)}))
            except ValueError as exc:
                self.status.setText(str(exc))

    def edit_run(self, edit):
        if not self.project or not self.project.detectors or not self.project.positions:
            self.status.setText("검출기 구성과 위치를 먼저 등록하세요.")
            return
        run = (
            self.project.run(self.runs.currentData()) if edit and self.runs.currentData() else None
        )
        dialog = RunDialog(self.project, run, self)
        if run:
            dialog.editors["run_id"].setReadOnly(True)
        if dialog.exec():
            try:
                result = dialog.result_model
                self.set_project(
                    self.project.validated_replace(
                        runs=tuple(r for r in self.project.runs if r != run) + (result,)
                    ),
                    result.run_id,
                )
            except ValueError as exc:
                self.status.setText(str(exc))

    def replace_run(self, run_id, **updates):
        self.set_project(
            self.project.validated_replace(
                runs=tuple(
                    r.validated_replace(**updates) if r.run_id == run_id else r
                    for r in self.project.runs
                )
            ),
            run_id,
        )

    def work(self, function, callback, *args):
        if not hasattr(self.controller, "submit"):
            self.status.setText("실제 연결 GUI에서 사용할 수 있습니다.")
            return
        if self.controller.job.state in ("running", "cancelling"):
            self.status.setText("진행 중인 작업이 끝난 뒤 실행하세요.")
            return
        self.busy = True
        self.previous_job = self.controller.job
        self.content.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.controller.set_job(
            JobView(state="running", stage="campaign", message="측정 도구 처리 중")
        )
        self.status.setText(
            "처리 중 · ROOT 전체 파일 무결성 검증은 파일 크기에 따라 시간이 걸립니다."
        )

        def finish(value):
            self.finish_work()
            try:
                callback(value)
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))

        def failure(message):
            self.finish_work()
            self.status.setText(f"작업 실패: {message}")

        self.controller.submit(function, finish, *args, failure=failure, category="campaign")

    def finish_work(self):
        self.busy = False
        self.content.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.controller.set_job(self.previous_job)

    def cancel(self):
        for request in self.controller.requests.copy():
            if getattr(request[0], "category", None) == "campaign":
                request[0].close(timeout=0.2)
                self.controller.requests.remove(request)
        self.finish_work()
        self.status.setText(
            "작업 취소됨. 생성한 manifest 파일이 있다면 무결성을 확인하고 다시 등록하세요."
        )

    def import_selected(self):
        run_id = self.runs.currentData()
        if not run_id:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "새 manifest JSON 이름 (기존 파일 덮어쓰기 불가)",
            f"{run_id}_manifest.json",
            "JSON (*.json)",
        )
        if path:
            self.work(
                import_run,
                lambda value: self.replace_run(
                    run_id, manifest_path=str(Path(path).resolve()), result_path=None
                ),
                self.project.model_dump(mode="json"),
                run_id,
                path,
            )

    def prepare_analysis(self):
        run_id = self.runs.currentData()
        if not run_id:
            return
        try:
            manifest = checked_manifest(self.project, run_id)
            if manifest_context(manifest).role in ("source", "source_background"):
                self.pages.setCurrentIndex(2)
                self.status.setText(
                    "선원/선원 배경은 선원 파형 도구로 확인합니다. IBD 선택은 적용하지 않습니다."
                )
                return
            path, _ = QFileDialog.getOpenFileName(
                self, "이 run에 사용할 분석 profile JSON 선택", "", "JSON (*.json)"
            )
            if not path:
                return
            from ibd_analysis.contracts import AnalysisConfig
            from ibd_analysis.jobs.spec import RunSpec, code_snapshot

            config = AnalysisConfig.read_json(path)
            if not hasattr(self.controller, "spec"):
                from .runtime import ConnectedController, Desktop

                spec = RunSpec(
                    manifest=manifest,
                    config=config,
                    parts=tuple(f.part for f in manifest.files),
                    calibration_base=str(Path(path).resolve().parent),
                    cache_directory=str((Path.cwd() / "cache" / "campaign").resolve()),
                )
                controller = ConnectedController(spec, Path.cwd() / "results" / spec.identity())
                controller.campaign_project = self.project
                controller.campaign_path = self.path
                desktop = Desktop(controller)
                self.controller.desktops.append(desktop)
                return
            candidate = self.controller.spec.validated_replace(
                manifest=manifest,
                config=config,
                parts=tuple(f.part for f in manifest.files),
                code=code_snapshot(),
                calibration_base=str(Path(path).resolve().parent),
                reuse_s04=None,
                waveform_links=None,
            )
            self.controller.spec = candidate
            self.controller.draft, self.controller.draft_error = config, None
            self.controller.links = None
            self.controller.dataset_ready(manifest.model_dump(mode="json"))
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def attach_result(self):
        run_id = self.runs.currentData()
        if not run_id:
            return
        path = QFileDialog.getExistingDirectory(self, "이 run 전체의 완료 결과 폴더")
        if path:
            self.work(
                checked_result,
                lambda value: self.replace_run(run_id, result_path=value["directory"]),
                self.project.model_dump(mode="json"),
                run_id,
                path,
            )

    def bind_calibration(self):
        run_id = self.runs.currentData()
        if not run_id:
            return
        try:
            manifest = checked_manifest(self.project, run_id)
            path, _ = QFileDialog.getOpenFileName(
                self, "검증 근거가 있는 교정 artifact JSON", "", "JSON (*.json)"
            )
            if not path:
                return
            from ibd_analysis.features.calibration import CalibrationArtifact
            from ibd_analysis.io.cache import sha256_file

            artifact = CalibrationArtifact.read_json(path)
            evidence, ok = QInputDialog.getMultiLineText(
                self, "교정 적용 근거", "현재 조성·HV·DAQ에 이 교정을 적용할 측정 근거:"
            )
            if not ok or not evidence.strip():
                return
            binding = CalibrationBinding(
                artifact_sha256=sha256_file(path),
                detector_configuration_sha256=self.project.context(run_id).detector.fingerprint(),
                dsp_sha256=artifact.dsp.fingerprint(),
                acquisition_config_sha256=tuple(
                    sorted({f.embedded_config_sha256 for f in manifest.files})
                ),
                evidence=evidence.strip(),
            )
            bindings = tuple(
                b
                for b in self.project.calibration_bindings
                if (b.artifact_sha256, b.detector_configuration_sha256)
                != (binding.artifact_sha256, binding.detector_configuration_sha256)
            ) + (binding,)
            runs = tuple(
                r.validated_replace(
                    calibration_artifacts=tuple(
                        dict.fromkeys((*r.calibration_artifacts, binding.artifact_sha256))
                    )
                )
                if r.run_id == run_id
                else r
                for r in self.project.runs
            )
            self.set_project(
                self.project.validated_replace(calibration_bindings=bindings, runs=runs), run_id
            )
            self.status.setText(
                "적용 근거 등록 완료. 새 manifest를 생성하세요. "
                "기존 교정의 segment·범위 검사는 계속 적용됩니다."
            )
        except (ValueError, OSError, TypeError) as exc:
            self.status.setText(str(exc))

    def _comparison_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(
            label(
                "완료 결과를 연결한 run의 후보율을 비교합니다. "
                "DAQ·배경·출력·효율 보정 전이며 IBD 신호율이 아닙니다."
            )
        )
        button = QPushButton("연결된 결과 검증 및 거리 그래프 생성")
        button.clicked.connect(self.compare)
        layout.addWidget(button)
        self.comparison_info = readonly_text("")
        layout.addWidget(self.comparison_info)
        self.comparison_figure = Figure(figsize=(10, 5))
        self.comparison_canvas = FigureCanvasQTAgg(self.comparison_figure)
        self.comparison_canvas.setMinimumHeight(360)
        layout.addWidget(NavigationToolbar2QT(self.comparison_canvas, self))
        layout.addWidget(self.comparison_canvas)
        save = QPushButton("거리 그래프·수치 저장 (PNG/PDF/CSV/JSON)")
        save.clicked.connect(lambda: self.export("comparison"))
        layout.addWidget(save)
        self.pages.addTab(page, "거리 비교")

    def compare(self):
        if self.project:
            self.work(comparison, self.show_comparison, self.project.model_dump(mode="json"))

    def show_comparison(self, document):
        self.comparison_document = document
        self.comparison_info.setPlainText(
            document["notice"]
            + "\n"
            + "\n".join(
                f"{r['run_id']}: {r['accepted_candidates']} 후보 / {r['analysis_exposure_s']:.3f} s"
                for r in document["rows"]
            )
            + "\n"
            + "\n".join(f"제외 {e['run_id']}: {e['error']}" for e in document["errors"])
        )
        draw_comparison(self.comparison_figure, document)
        self.comparison_canvas.draw_idle()
        self.status.setText(
            f"검증된 결과 {len(document['rows'])}개 · 제외 {len(document['errors'])}개"
        )

    def _psd_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(
            label(
                "측정 등록에서 선택한 run을 사용합니다. ROOT 파형의 새 total/tail 적분이며 "
                "기존 Charge와 다른 관측량입니다.\n"
                "선원 전체를 중성자로 라벨링하지 않습니다. "
                "PSD cut·MeV 교정·효율은 적용하지 않습니다."
            )
        )
        form = QFormLayout()
        self.psd_other = QComboBox()
        form.addRow("같은 검출기 구성의 비교 run", self.psd_other)
        self.psd_fields = {}
        for key, caption, default, low, high in (
            ("total_start_ns", "Peak 기준 total 시작 [ns]", -20, -1000, 0),
            ("total_stop_ns", "Peak 기준 total 종료 [ns]", 300, 2, 2000),
            ("tail_start_ns", "Peak 기준 tail 시작 [ns]", 40, 0, 2000),
            ("baseline_samples", "맨 앞 baseline sample 수", 100, 2, 500),
            ("entry_start", "Run 내 시작 entry (파일 part 순서)", 0, 0, 2000000000),
            ("max_records", "최대 분석 record 수", 5000, 1, 100000),
        ):
            editor = QSpinBox()
            editor.setRange(low, high)
            editor.setValue(default)
            self.psd_fields[key] = editor
            form.addRow(caption, editor)
        self.psd_polarity = QComboBox()
        self.psd_polarity.addItems(["falling", "rising"])
        form.addRow("기록된 트리거 polarity", self.psd_polarity)
        layout.addLayout(form)
        button = QPushButton("선택한 파형 구간의 PSD 그래프 생성")
        button.clicked.connect(self.run_psd)
        layout.addWidget(button)
        self.psd_info = readonly_text("")
        layout.addWidget(self.psd_info)
        self.psd_figure = Figure(figsize=(12, 5))
        self.psd_canvas = FigureCanvasQTAgg(self.psd_figure)
        self.psd_canvas.setMinimumHeight(360)
        layout.addWidget(NavigationToolbar2QT(self.psd_canvas, self))
        layout.addWidget(self.psd_canvas)
        save = QPushButton("PSD 그래프·수치 저장 (PNG/PDF/CSV/JSON)")
        save.clicked.connect(lambda: self.export("psd"))
        layout.addWidget(save)
        self.pages.addTab(page, "선원 파형·PSD")

    def run_psd(self):
        run_id = self.runs.currentData()
        if not run_id:
            return
        try:
            settings = PsdSettings(
                **{k: w.value() for k, w in self.psd_fields.items()},
                polarity=self.psd_polarity.currentText(),
            )
            run_ids = [run_id]
            if self.psd_other.currentData():
                run_ids.append(self.psd_other.currentData())
            self.work(
                studies,
                self.show_psd,
                self.project.model_dump(mode="json"),
                run_ids,
                settings.model_dump(mode="json"),
            )
        except ValueError as exc:
            self.status.setText(str(exc))

    def show_psd(self, documents):
        self.documents = documents
        self.psd_info.setPlainText("\n\n".join(psd_summary(d) for d in documents))
        draw_studies(self.psd_figure, documents)
        self.psd_canvas.draw_idle()
        self.status.setText(
            "파형 구간 분석 완료 · 신호 수용률과 배경 누설은 아직 검증되지 않았습니다."
        )

    def export(self, kind):
        document = self.comparison_document if kind == "comparison" else self.documents
        if not document:
            self.status.setText("먼저 그래프를 생성하세요.")
            return
        base = QFileDialog.getExistingDirectory(self, "내보낼 상위 폴더")
        if base:
            try:
                path = Path(base) / f"ibd_{kind}_{datetime.now():%Y%m%d_%H%M%S_%f}"
                if self.project:
                    for run in self.project.runs:
                        if run.result_path and path.is_relative_to(Path(run.result_path).resolve()):
                            raise ValueError("기존 결과 폴더 밖으로 내보내세요.")
                output = (export_comparison if kind == "comparison" else export_studies)(
                    document, path
                )
                self.status.setText(f"저장 완료: {output}")
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))


class CampaignSession(QObject):
    """Standalone registration can start before any IBD result exists."""

    def __init__(self, project=None, path=None):
        super().__init__()
        self.campaign_project, self.campaign_path = project, path
        self.job = JobView()
        self.requests, self.desktops = [], []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(50)

    def set_job(self, value):
        self.job = value

    def submit(self, function, callback, *args, failure=None, category=None):
        from ibd_analysis.jobs.worker import ProcessTask

        task = ProcessTask(function, *args)
        task.category = category
        self.requests.append((task, callback, failure))

    def poll(self):
        for request in self.requests.copy():
            task, callback, failure = request
            for value in task.poll():
                if value.get("terminal"):
                    self.requests.remove(request)
                    task.close()
                    if value["state"] == "complete":
                        callback(value["value"])
                    elif failure:
                        failure(value["message"])
                    break

    def close(self):
        self.timer.stop()
        for task, _, _ in self.requests:
            task.close(timeout=0.2)
        self.requests.clear()


class CampaignWindow(QMainWindow):
    def __init__(self, session):
        super().__init__()
        from .window import STYLE

        self.session = session
        self.setWindowTitle("IBD · 필드 측정 프로젝트")
        self.setStyleSheet(STYLE)
        self.resize(1320, 940)
        self.panel = CampaignPanel(session)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.panel)
        self.setCentralWidget(scroll)

    def closeEvent(self, event):
        self.session.close()
        super().closeEvent(event)
