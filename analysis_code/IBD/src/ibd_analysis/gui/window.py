"""S05 Qt Widgets application shell; backend actions are controller signals."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ibd_analysis.contracts import CutFlag, QualityFlag

from .analysis_plots import AnalysisPlotsPanel
from .campaign import CampaignPanel
from .models import CandidateTableModel, flags, number
from .profiles import ProfileEditor
from .viewmodels import CandidateQuery
from .widgets import ChartPanel, EventPanel, label, readonly_text, small_table

STYLE = """
QMainWindow, QWidget { background: #f4f7fa; color: #233342; }
QLabel#title { font-size: 23px; font-weight: 600; color: #163b55; }
QLabel#provenance { background: #fff1cf; color: #63430a; padding: 9px; border-radius: 5px; }
QLabel#config_state { background: #e3eef7; padding: 8px; border-radius: 5px; }
QGroupBox { border: 1px solid #cbd6df; border-radius: 5px; margin-top: 12px; padding-top: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; color: #214d68; }
QTabBar::tab { padding: 10px 14px; }
QTabBar::tab:selected { background: #dcebf5; color: #164f72; }
QLineEdit, QPlainTextEdit, QTableView, QComboBox {
    background: white; selection-background-color: #b7dbee; selection-color: #163b55;
}
QPushButton {
    background: #e2edf5; border: 1px solid #b3c8d7; padding: 6px 12px; border-radius: 4px;
}
QPushButton:disabled { background: #edf0f2; color: #76828d; border-color: #d2d9df; }
QPushButton:hover:enabled { background: #cde2f0; }
QHeaderView::section { background: #e7eef4; padding: 6px; border: 1px solid #d3dde5; }
"""


def page():
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setSpacing(10)
    return widget, layout


def scroll(widget):
    container = QScrollArea()
    container.setWidgetResizable(True)
    container.setWidget(widget)
    return container


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.snapshot = controller.snapshot
        self.parts = {f.file_id: f.part for f in self.snapshot.manifest.files}
        self.setWindowTitle("IBD · prompt–delayed 후보 탐색")
        self.resize(1420, 960)
        self.setStyleSheet(STYLE)
        self._restoring_selection = False
        center, layout = page()
        self.setCentralWidget(center)
        title = label("IBD  |  prompt–delayed 후보 탐색")
        title.setObjectName("title")
        layout.addWidget(title)
        self.provenance = label(self.snapshot.provenance)
        self.provenance.setObjectName("provenance")
        if self.snapshot.result.result_kind == "synthetic_fixture":
            self.provenance.setText(
                "개발용 합성 FIXTURE · 실제 측정 결과 아님\n" + self.snapshot.provenance
            )
        layout.addWidget(self.provenance)
        self.config_state = label()
        self.config_state.setObjectName("config_state")
        layout.addWidget(self.config_state)
        self.message = label()
        self.message.setStyleSheet("color: #98422e;")
        layout.addWidget(self.message)
        toolbar = QHBoxLayout()
        if hasattr(controller, "new_dataset_requested"):
            new_button = QPushButton("새 데이터 분석")
            new_button.clicked.connect(lambda: controller.request_action("open_dataset"))
            toolbar.addWidget(new_button)
        self.load_button = QPushButton("Profile 불러오기")
        self.save_button = QPushButton("편집 profile 저장 / 복제")
        self.preview_button = QPushButton("Preview 실행")
        self.full_button = QPushButton("전체 실행")
        for button in (self.load_button, self.save_button, self.preview_button, self.full_button):
            toolbar.addWidget(button)
        toolbar.addStretch()
        if hasattr(controller, "spec"):
            scope_button = QPushButton("분석 part 범위")
            scope_button.clicked.connect(lambda: controller.request_action("scope"))
            toolbar.addWidget(scope_button)
            settings_button = QPushButton("실행 설정 불러오기")
            settings_button.clicked.connect(lambda: controller.request_action("settings"))
            toolbar.addWidget(settings_button)
            self.full_button.setText("선택 범위 실행")
        layout.addLayout(toolbar)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.tabs.addTab(scroll(self._data_page()), "데이터·설정")
        self.tabs.addTab(scroll(self._dq_page()), "데이터 품질")
        self.editor = ProfileEditor(controller)
        self.tabs.addTab(scroll(self.editor), "교정·cut")
        self.tabs.addTab(scroll(self._coincidence_page()), "Coincidence·배경")
        self.tabs.addTab(self._candidates_page(), "후보표")
        self.tabs.addTab(scroll(self._details_page()), "사건 상세")
        self.tabs.addTab(scroll(self._jobs_page()), "작업·결과")
        self.analysis_plots = AnalysisPlotsPanel(self.snapshot.analysis_plots)
        self.tabs.addTab(scroll(self.analysis_plots), "분석 그래프")
        self.campaign_panel = CampaignPanel(controller)
        self.tabs.addTab(scroll(self.campaign_panel), "필드 측정")
        self.load_button.clicked.connect(self._load_dialog)
        self.save_button.clicked.connect(self._save_dialog)
        self.preview_button.clicked.connect(lambda: controller.request_action("preview"))
        self.full_button.clicked.connect(lambda: controller.request_action("full"))
        controller.draft_changed.connect(self._draft_changed)
        controller.rows_changed.connect(self._replace_rows)
        controller.selection_changed.connect(self._pair_selected)
        controller.details_ready.connect(self._show_details)
        controller.details_failed.connect(self._detail_failed)
        controller.job_changed.connect(self._job_changed)
        self._draft_changed()
        self._job_changed(controller.job)
        if self.model.rowCount():
            self.table.selectRow(0)
        self.statusBar().showMessage(
            "main ch0/1 · ch2 OR ch3 · "
            + ("분석 작업 연결" if controller.connected else "fixture 화면")
        )

    def _data_page(self):
        widget, layout = page()
        manifest = self.snapshot.manifest
        layout.addWidget(
            label(
                f"Dataset {manifest.dataset_id} · {manifest.kind}\n"
                f"manifest SHA256 {manifest.fingerprint()}\n"
                "main ch0/1 · veto ch2 OR ch3 · ch2/3는 record-only · "
                "ChannelMask는 기록 유무이며 hit 판정이 아닙니다."
            )
        )
        buttons = QHBoxLayout()
        for title, action in (
            ("데이터 폴더 연결", "open_dataset"),
            ("RAW/cache binding 연결", "link_raw"),
        ):
            button = QPushButton(title)
            button.setEnabled(self.controller.connected)
            button.setToolTip("새 데이터는 별도 시작 화면에서 파일과 조건을 선택합니다.")
            button.clicked.connect(
                lambda checked=False, a=action: self.controller.request_action(a)
            )
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.inventory = small_table(
            [
                "Part",
                "파일",
                "Entries",
                "Tree",
                "원본 fingerprint",
                "embedded config",
                "RAW locator",
            ],
            [
                (
                    f.part,
                    f.input_fingerprint.path,
                    f.entry_count,
                    f"{f.tree_name};{f.tree_cycle}",
                    f.input_fingerprint.verification,
                    f.config_hash_verification,
                    f.resolved_raw_path or "미연결",
                )
                for f in manifest.files
            ],
        )
        self.inventory.setMinimumHeight(150)
        self.inventory.setColumnWidth(1, 320)
        layout.addWidget(self.inventory)
        layout.addWidget(label("Preview / 결과 범위 · 각 part는 독립 segment"))
        segment_rows = []
        for s in manifest.segments:
            anchor = s.wall_clock_anchor
            wall = (
                datetime.fromtimestamp(anchor.unix_s, ZoneInfo("Asia/Seoul")).isoformat()
                + f" · precision {anchor.precision_ns} ns"
                if anchor
                else "KST anchor 없음"
            )
            scopes = [
                f"{v.start_ns} ≤ t < {v.stop_ns} ns · {v.description}"
                for v in self.snapshot.scopes
                if v.segment_id == s.segment_id
            ]
            segment_rows.append(
                (
                    self.parts[s.file_id],
                    f"{s.entry_start} ≤ entry < {s.entry_stop}",
                    s.elapsed_ns / 1e9,
                    s.boundary_reason,
                    s.gap_before_wall_s,
                    wall,
                    "\n".join(scopes) or "preview 범위 지정 없음",
                )
            )
        self.scope_table = small_table(
            ["Part", "Entry 범위", "Elapsed [s]", "경계", "Wall gap [s]", "KST anchor", "Preview"],
            segment_rows,
        )
        self.scope_table.setMinimumHeight(150)
        self.scope_table.setColumnWidth(5, 270)
        self.scope_table.setColumnWidth(6, 400)
        layout.addWidget(self.scope_table)
        caps = self.snapshot.result.capabilities
        self.capabilities = small_table(
            ["입력 capability", "상태", "근거"],
            [
                (name, getattr(caps, name).status, getattr(caps, name).reason)
                for name in type(caps).model_fields
                if name != "schema_version"
            ],
        )
        self.capabilities.setMinimumHeight(260)
        self.capabilities.setColumnWidth(0, 210)
        layout.addWidget(self.capabilities)
        setup = manifest.user_setup
        layout.addWidget(
            label(
                f"설치 정보 ({setup.provenance}): Gd-LS {number(setup.gd_concentration_percent)}% "
                f"({setup.gd_concentration_basis}) · HDPE {number(setup.hdpe_mm)} mm "
                f"+ Pb {number(setup.lead_mm)} mm\n"
                f"충전량 {number(setup.fill_litres)} L · veto {setup.veto_placement}\n"
                f"채널 방향 {setup.channel_side_mapping or 'unknown'}"
            )
        )
        simulation = manifest.simulation_reference
        from ibd_analysis.campaign.models import manifest_context

        context = manifest_context(manifest)
        layout.addWidget(
            label(
                f"측정 프로젝트 {context.campaign_id} · run {context.run_id} · {context.role}\n"
                f"구성 {context.detector.configuration_id} · "
                f"DIN {number(context.detector.din_percent)}% "
                f"({context.detector.din_basis}) · 위치 {context.position.label} · "
                f"거리 {number(context.position.distance_m)} m\n" + "\n".join(context.notices())
                if context
                else "기존 형식의 결과: 측정 프로젝트·DIN·거리 정보는 등록되지 않았습니다."
            )
        )
        layout.addWidget(
            label(
                "Simulation reference: "
                + (
                    f"Gd mass fraction {simulation.gd_mass_fraction} · "
                    f"full-fill {simulation.full_fill_litres} L · "
                    "veto geometry 없음 · neutron false\n" + "\n".join(simulation.differences)
                    if simulation
                    else "이 manifest에 연결된 MC reference 없음. "
                    "실제 설치의 3D 배치/효율은 미확정."
                )
            )
        )
        layout.addWidget(label("\n".join(manifest.warnings)))
        return widget

    def _dq_page(self):
        widget, layout = page()
        layout.addWidget(
            label(
                "전달된 진단 record · main QC와 veto tag를 별도로 표시합니다. "
                "미관측은 no_signal과 구분합니다.\n"
                "차트는 backend가 제공한 진단만 표시합니다. "
                "baseline RMS / pileup 통계는 scalar에서 unavailable입니다."
            )
        )
        self.dq_part = QComboBox()
        self.dq_part.addItem("모든 part", None)
        for f in self.snapshot.manifest.files:
            self.dq_part.addItem(f"part{f.part:02d}", f.file_id)
        layout.addWidget(self.dq_part)
        self.dq_details = self.snapshot.diagnostics
        self.dq_table = small_table(
            ["Part", "Entry", "ch2", "ch3", "OR tag", "main QC", "feature 상태", "local [μs]"],
            [
                (
                    self.parts[d.event.source.file_id],
                    d.event.source.entry_index,
                    d.tag.ch2.state,
                    d.tag.ch3.state,
                    d.tag.state,
                    flags(d.event.main_quality_mask, QualityFlag),
                    d.event.feature_status,
                    d.event.local_ns / 1000,
                )
                for d in self.dq_details
            ],
        )
        self.dq_table.setMinimumHeight(280)
        self.dq_table.setColumnWidth(5, 240)
        self.dq_table.itemSelectionChanged.connect(self._dq_selected)
        self.dq_part.currentIndexChanged.connect(self._dq_filter)
        layout.addWidget(self.dq_table)
        self.dq_inspector = EventPanel(
            "진단 사건 · 결과 config 기준", self.snapshot.manifest, self.snapshot.result.config
        )
        # Scalar/OR diagnostics remain inspectable even when no candidate includes the event.
        layout.addWidget(self.dq_inspector)
        for view in self.snapshot.dq_charts:
            layout.addWidget(ChartPanel(view))
        layout.addWidget(label("GTI / bad-time / stream-unknown · 제공된 interval과 제외 이유"))
        interval_rows = []
        for segment in self.snapshot.manifest.segments:
            for kind in ("good_intervals", "bad_intervals", "stream_unknown_intervals"):
                for interval in getattr(segment, kind):
                    interval_rows.append(
                        (
                            self.parts[segment.file_id],
                            kind,
                            interval.start_ns,
                            interval.stop_ns,
                            interval.reason,
                        )
                    )
        layout.addWidget(
            small_table(["Part", "상태", "시작 ≤ t [ns]", "t < 끝 [ns]", "이유"], interval_rows)
        )
        button = QPushButton("선택 DQ 구간 저장")
        button.setEnabled(False)
        button.setToolTip("시간 구간 수동 편집은 현재 지원하지 않습니다")
        layout.addWidget(button)
        return widget

    def _dq_selected(self):
        rows = self.dq_table.selectionModel().selectedRows()
        if rows:
            self.dq_inspector.set_detail(self.dq_details[rows[0].row()])

    def _dq_filter(self):
        file_id = self.dq_part.currentData()
        self.dq_table.clearSelection()
        self.dq_inspector.clear()
        for i, detail in enumerate(self.dq_details):
            self.dq_table.setRowHidden(
                i, file_id is not None and detail.event.source.file_id != file_id
            )

    def _coincidence_page(self):
        widget, layout = page()
        result = self.snapshot.result
        layout.addWidget(
            label(
                f"표시 결과: {result.result_label} · {result.status} · "
                f"rows {result.candidate_count}\n"
                "후보별 선택 상태와 cutflow의 모집단을 함께 확인하세요.\n"
                "상관 excess는 확정 IBD 수/검출 유의도가 아닙니다."
            )
        )
        charts = QWidget()
        grid = QGridLayout(charts)
        for i, view in enumerate(self.snapshot.charts):
            chart = ChartPanel(view)
            chart.pair_clicked.connect(self.select_pair_id)
            grid.addWidget(chart, i // 2, i % 2)
        layout.addWidget(charts)
        layout.addWidget(label("Cutflow · record/pair population · veto 전/후"))
        self.cutflow_table = small_table(
            ["Stage", "Population", "Entered", "Passed", "Rejected", "Unknown"],
            [
                (r.stage, r.population, r.entered, r.passed, r.rejected, r.unknown)
                for r in result.cutflow
            ],
        )
        layout.addWidget(self.cutflow_table)
        if not result.cutflow:
            layout.addWidget(
                label("현재 결과에 cutflow가 없습니다.")
            )
        backgrounds = {b.control: b for b in result.backgrounds}
        self.background_table = small_table(
            ["Control", "검증", "On", "Off", "α", "signed excess", "Variance", "공유 covariance"],
            [
                (
                    name,
                    backgrounds[name].status,
                    backgrounds[name].on_count,
                    backgrounds[name].off_count,
                    backgrounds[name].alpha,
                    backgrounds[name].excess,
                    backgrounds[name].variance,
                    backgrounds[name].shared_event_covariance,
                )
                if name in backgrounds
                else (name, "unavailable · 제공 없음", None, None, None, None, None, None)
                for name in ("off_time", "reverse", "muon_tagged", "post_muon")
            ],
        )
        self.background_table.setMinimumHeight(190)
        layout.addWidget(self.background_table)
        for background in result.backgrounds:
            layout.addWidget(
                label(
                    f"{background.control}: α 정의 {background.alpha_definition}\n"
                    f"오차 {background.uncertainty_method} · 수용률 근거 "
                    + ("; ".join(background.acceptance_evidence) or "미제공")
                )
            )
        layout.addWidget(label("Reactor ON/OFF: 운전 로그 unknown · subtraction 없음"))
        if self.snapshot.background_details:
            sidecar = self.snapshot.background_details
            layout.addWidget(label("Background 설정·seed·shift별 정규화·공분산 / 미검증 근거"))
            values = {
                key: sidecar[key]
                for key in (
                    "background_config",
                    "alpha_uncertainty",
                    "alpha_total_uncertainty",
                    "alpha_model_systematic_uncertainty",
                    "uncertainty",
                    "shift_normalizations",
                    "control_exposure_definitions",
                    "unvalidated_reasons",
                )
            }
            layout.addWidget(readonly_text(json.dumps(values, ensure_ascii=False, indent=2)))
        exposure = result.exposure
        self.exposure_text = label()
        if exposure:
            self.exposure_text.setText(
                f"Elapsed observed {exposure.elapsed_observed_s} s · "
                f"good time {exposure.good_time_s} s\n"
                f"Observed-veto excluded {exposure.observed_veto_excluded_s} s · "
                f"analysis exposure {exposure.analysis_exposure_s} s\n"
                f"정의: {exposure.analysis_exposure_definition}\n"
                f"DAQ live time: {number(exposure.daq_live_time_s)} s · "
                f"{exposure.daq_live_time.status}\n"
                f"Pair acceptance: {exposure.pair_acceptance.status} · "
                f"{number(exposure.pair_acceptance.value)} · {exposure.pair_acceptance.definition}"
            )
        else:
            self.exposure_text.setText("노출 요약 미제공")
        layout.addWidget(self.exposure_text)
        layout.addWidget(label("\n".join(result.warnings)))
        return widget

    def _candidates_page(self):
        widget, layout = page()
        controls = QHBoxLayout()
        self.filter_text = QLineEdit()
        self.filter_text.setPlaceholderText("Stable pair/source ID, part 또는 entry 검색")
        self.filter_state = QComboBox()
        self.filter_state.addItems(("all", "accepted", "rejected", "unevaluated"))
        self.filter_button = QPushButton("표 필터 적용")
        self.clear_filter = QPushButton("필터 해제")
        for control in (self.filter_text, self.filter_state, self.filter_button, self.clear_filter):
            control.setEnabled(self.controller.query_enabled)
            controls.addWidget(control)
        layout.addLayout(controls)
        self.row_summary = label()
        layout.addWidget(self.row_summary)
        self.table = QTableView()
        self.table.setObjectName("candidate_table")
        self.model = CandidateTableModel(
            self.controller.rows, self.snapshot.result.config_hash, self.parts
        )
        self.model.load_failed.connect(self.message.setText)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionsClickable(self.controller.query_enabled)
        self.table.horizontalHeader().sectionClicked.connect(self._sort)
        self.table.setColumnWidth(0, 310)
        self.table.setColumnWidth(5, 280)
        self.table.setColumnWidth(6, 280)
        self.table.setColumnWidth(11, 350)
        self.table.selectionModel().selectionChanged.connect(self._table_selection)
        self.table.doubleClicked.connect(lambda _: self.tabs.setCurrentIndex(5))
        layout.addWidget(self.table, 1)
        self.selected_id = label("후보 선택 대기")
        layout.addWidget(self.selected_id)
        actions = QHBoxLayout()
        self.copy_id = QPushButton("Stable pair ID 복사")
        self.copy_id.clicked.connect(self._copy_id)
        show_detail = QPushButton("Prompt / delayed 상세")
        show_detail.clicked.connect(lambda: self.tabs.setCurrentIndex(5))
        export = QPushButton("CSV / Parquet 내보내기")
        export.setEnabled(False)
        export.setToolTip("저장된 결과 전체의 그림·표·보고서를 내보냅니다.")
        for button in (self.copy_id, show_detail, export):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.filter_button.clicked.connect(self._filter)
        self.filter_text.returnPressed.connect(self._filter)
        self.clear_filter.clicked.connect(self._clear_filter)
        self._row_count()
        return widget

    def _details_page(self):
        widget, layout = page()
        self.pair_summary = label("후보 선택 대기")
        layout.addWidget(self.pair_summary)
        self.cut_details = label()
        layout.addWidget(self.cut_details)
        columns = QHBoxLayout()
        self.prompt_panel = EventPanel(
            "Prompt · ch0–3", self.snapshot.manifest, self.snapshot.result.config
        )
        self.delayed_panel = EventPanel(
            "Delayed · ch0–3", self.snapshot.manifest, self.snapshot.result.config
        )
        columns.addWidget(self.prompt_panel)
        columns.addWidget(self.delayed_panel)
        layout.addLayout(columns)
        return widget

    def _jobs_page(self):
        widget, layout = page()
        self.job_state = label()
        self.progress = QProgressBar()
        self.job_message = readonly_text()
        layout.addWidget(self.job_state)
        layout.addWidget(self.progress)
        layout.addWidget(self.job_message)
        controls = QHBoxLayout()
        self.cancel_button = QPushButton("작업 취소")
        self.resume_button = QPushButton("Checkpoint 재개")
        reopen = QPushButton("결과 재열기")
        reopen.setEnabled(self.controller.connected)
        reopen.setToolTip("저장된 결과의 입력·설정·파일 무결성을 확인하고 엽니다.")
        self.export_button = QPushButton("표시 결과 전체 Export")
        self.export_button.setToolTip(
            "저장된 전체 후보·config·그림·보고서; 검색 필터/편집 설정 제외"
        )
        for button in (self.cancel_button, self.resume_button, reopen, self.export_button):
            controls.addWidget(button)
        self.cancel_button.clicked.connect(lambda: self.controller.request_action("cancel"))
        self.resume_button.clicked.connect(lambda: self.controller.request_action("resume"))
        reopen.clicked.connect(lambda: self.controller.request_action("reopen"))
        self.export_button.clicked.connect(lambda: self.controller.request_action("export"))
        layout.addLayout(controls)
        result = self.snapshot.result
        layout.addWidget(
            label(
                f"표시 결과 status: {result.status} · {result.result_kind}\n"
                f"완료 stage: {', '.join(result.completed_stages) or '없음'}\n"
                f"code revision: {result.code_revision}\n"
                f"algorithm versions: {json.dumps(result.algorithm_versions, ensure_ascii=False)}\n"
                f"result config: {result.config_hash}\nmanifest: {result.manifest_hash}\n"
                + (
                    "fixture_serialization은 실제 분석 job 완료가 아닙니다."
                    if result.result_kind == "synthetic_fixture"
                    else "저장 결과와 편집/실행 설정을 구분합니다."
                )
            )
        )
        layout.addStretch()
        return widget

    def _draft_changed(self):
        result = self.snapshot.result
        config = self.controller.draft
        state = (
            "입력 오류 / 실행 불가"
            if self.controller.draft_error
            else ("편집됨 · 표시 결과는 이전 설정" if self.controller.dirty else "결과 설정과 일치")
        )
        self.config_state.setText(
            f"결과: {result.config.profile_name} · {result.config.prompt.unit} · "
            f"{result.config_hash[:16]}… · {result.status}\n"
            f"편집: {config.profile_name} · {config.prompt.unit} · "
            f"{config.fingerprint()[:16]}… (마지막 유효 설정) · {state}"
            + (
                f"\n다음 실행 범위: part {list(self.controller.spec.parts)} · "
                f"{self.controller.spec.mode}"
                if hasattr(self.controller, "spec")
                else ""
            )
        )
        self.config_state.setToolTip(
            f"result config SHA256: {result.config_hash}\ndraft SHA256: {config.fingerprint()}"
        )
        self.save_button.setEnabled(self.controller.draft_error is None)
        self.preview_button.setEnabled(self.controller.can_run)
        self.full_button.setEnabled(self.controller.can_run)
        for button in (self.preview_button, self.full_button):
            button.setToolTip(
                "S06 backend/process 미연결"
                if not self.controller.connected
                else (self.controller.draft_error or "편집 중 설정으로 요청")
            )
        if hasattr(self, "resume_button"):
            job = self.controller.job
            self.resume_button.setEnabled(
                self.controller.connected
                and job.state in ("cancelled", "failed")
                and bool(job.checkpoint_path)
                and self.controller.draft_error is None
                and job.config_hash == config.fingerprint()
                and getattr(self.controller, "resume_dependencies_match", True)
            )

    def _filter(self):
        current = self.controller.query
        self.controller.request_query(
            CandidateQuery(
                self.filter_text.text().strip(),
                self.filter_state.currentText(),
                current.sort_key,
                current.descending,
            )
        )

    def _clear_filter(self):
        self.filter_text.clear()
        self.filter_state.setCurrentText("all")
        self._filter()

    def _sort(self, column):
        current = self.controller.query
        key = self.model.columns[column][0]
        descending = not current.descending if current.sort_key == key else False
        self.table.horizontalHeader().setSortIndicatorShown(True)
        self.table.horizontalHeader().setSortIndicator(
            column, Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        )
        self.controller.request_query(
            CandidateQuery(
                self.filter_text.text().strip(),
                self.filter_state.currentText(),
                key,
                descending,
            )
        )

    def _replace_rows(self, rows):
        selected = self.controller.selected_pair
        pair_id = selected.pair_id if selected else None
        self._restoring_selection = True
        try:
            self.model.replace_rows(rows)
            index = rows.find_row(pair_id) if pair_id else None
            if index is not None:
                self.table.selectRow(index)
                self.table.scrollTo(self.model.index(index, 0))
        finally:
            self._restoring_selection = False
        if index is None:
            self.controller.select_pair(None)
        else:
            self.controller.select_pair(self.model.pair_at(index))
        self._row_count()

    def _row_count(self):
        self.row_summary.setText(
            f"표시 {self.model.rowCount():,} / "
            f"전체 {self.snapshot.result.candidate_count:,} rows · "
            f"{self.model.page_size}행씩 조회 · 필터/정렬은 표에만 적용 · 결과 cut/차트는 유지"
        )

    def _table_selection(self, *_):
        if self._restoring_selection:
            return
        selected = self.table.selectionModel().selectedRows()
        try:
            self.controller.select_pair(self.model.pair_at(selected[0].row()) if selected else None)
        except (ValueError, LookupError, OSError) as exc:
            self.controller.select_pair(None)
            self.message.setText(str(exc))

    def select_pair_id(self, pair_id):
        row = self.controller.rows.find_row(pair_id)
        if row is None:
            self.message.setText("현재 표 필터에 없는 pair ID입니다. 필터 해제 후 선택하세요.")
            return False
        self.table.selectRow(row)
        self.table.scrollTo(self.model.index(row, 0))
        return True

    def _copy_id(self):
        pair = self.controller.selected_pair
        if pair:
            QApplication.clipboard().setText(pair.pair_id)

    def _pair_selected(self, pair):
        self.prompt_panel.clear("검증된 scalar/파형 전달 대기" if pair else "후보 선택 대기")
        self.delayed_panel.clear("검증된 scalar/파형 전달 대기" if pair else "후보 선택 대기")
        self.copy_id.setEnabled(pair is not None)
        if pair is None:
            self.selected_id.setText("후보 선택 없음 · 필터에서 사라진 선택은 해제됩니다.")
            self.pair_summary.setText("후보 선택 대기")
            self.cut_details.clear()
            return
        self.selected_id.setText(pair.pair_id)
        self.pair_summary.setText(
            f"{pair.pair_id}\n{pair.selection_state} · Δt {pair.dt_ns / 1000:g} μs · "
            f"ch2 OR ch3: prompt {pair.prompt_tag} / delayed {pair.delayed_tag}\n"
            f"context {pair.context} · extra {number(pair.multiplicity_extra_count)} · "
            f"shares event {number(pair.shares_event)}\n"
            f"이전 observed muon 거리: P {number(pair.prompt_since_observed_muon_ns)} ns / "
            f"D {number(pair.delayed_since_observed_muon_ns)} ns\n"
            f"결과 config {pair.config_hash}"
        )
        self.cut_details.setText(
            " · ".join(
                f"{cut.name}: "
                + (
                    "미평가"
                    if not pair.evaluated_mask & cut.value
                    else "제외"
                    if pair.failed_mask & cut.value
                    else "통과"
                )
                for cut in CutFlag
            )
        )

    def _show_details(self, prompt, delayed):
        self.prompt_panel.set_detail(prompt)
        self.delayed_panel.set_detail(delayed)

    def _detail_failed(self, message):
        self.prompt_panel.clear("상세 조회 오류 · " + message)
        self.delayed_panel.clear("상세 조회 오류 · " + message)
        self.message.setText(message)

    def _job_changed(self, job):
        self.job_state.setText(f"Job: {job.state} · stage: {job.stage}")
        if job.total is None and job.state in ("running", "cancelling"):
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1000)
            value = int(job.completed / job.total * 1000) if job.total else 0
            self.progress.setValue(value)
        self.progress.setFormat(f"{job.completed:,} / {number(job.total)} · {job.state}")
        self.job_message.setPlainText(
            f"{job.message}\njob config {job.config_hash or '없음'}\n"
            f"output {job.output_path or '없음'}\ncheckpoint {job.checkpoint_path or '없음'}"
        )
        self.cancel_button.setEnabled(
            self.controller.connected and job.state == "running" and job.stage != "export"
        )
        self.export_button.setEnabled(
            self.controller.connected
            and getattr(self.controller, "result_directory", None) is not None
            and job.state not in ("running", "cancelling")
        )
        self._draft_changed()

    def _load_dialog(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Profile 불러오기", "", "JSON (*.json)")
        if filename:
            try:
                self.controller.load_profile(Path(filename))
                self.editor.populate()
                self.message.setText("Profile 불러옴 · 표시 결과는 결과 설정을 유지합니다.")
            except (ValueError, OSError) as exc:
                self.message.setText(f"Profile 불러오기 실패 · {exc}")

    def _save_dialog(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "편집 profile 저장", "profile.json", "JSON (*.json)"
        )
        if filename:
            try:
                self.controller.save_profile(Path(filename))
                self.message.setText(f"Profile 저장됨 · {filename}")
            except (ValueError, OSError) as exc:
                self.message.setText(f"Profile 저장 실패 · {exc}")


def launch(controller, *, screenshot: Path | None = None):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("IBD candidate browser")
    app.setStyle("Fusion")
    window = MainWindow(controller)
    window.show()
    if screenshot:

        def capture():
            screenshot.parent.mkdir(parents=True, exist_ok=True)
            ok = window.grab().save(str(screenshot))
            app.exit(0 if ok else 1)

        QTimer.singleShot(250, capture)
    return app.exec()
