"""Blank entry screen: select data, inspect files, configure cuts, start the shared job."""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ibd_analysis.jobs.datasets import prepare_analysis, profile_for_request, scan_inputs
from ibd_analysis.jobs.spec import RunSpec
from ibd_analysis.jobs.worker import ProcessTask

from .widgets import label
from .window import STYLE


class PathInput(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setPlaceholderText(
            "데이터 폴더 또는 ROOT 파일을 끌어 놓으세요. 여러 경로는 줄바꿈으로 구분합니다."
        )
        self.setMaximumHeight(78)
        self.setObjectName("data_paths")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.add_paths(
                [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
            )
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def add_paths(self, paths):
        values = list(dict.fromkeys(self.paths() + list(map(str, paths))))
        self.setPlainText("\n".join(values))

    def paths(self):
        return [line.strip() for line in self.toPlainText().splitlines() if line.strip()]


class StartWindow(QMainWindow):
    def __init__(self, *, inputs=(), output_root=None, metadata_directory=None):
        super().__init__()
        self.setWindowTitle("트럭 검출기 분석 · 새 데이터")
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1180, screen.width()), min(940, screen.height() - 60))
        self.setStyleSheet(STYLE)
        self.task = None
        self.task_kind = None
        self.rows = []
        self.desktops = []
        self.closed = False
        center = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(center)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(center)
        title = label("트럭 검출기 데이터 분석")
        title.setObjectName("title")
        layout.addWidget(title)
        layout.addWidget(
            label(
                "데이터 선택 → 파일 확인 → 분석 시작. "
                "파일명·주차 위치·기존 결과 폴더에 관계없이 새 분석을 만듭니다."
            )
        )
        buttons = QHBoxLayout()
        self.folder_button = QPushButton("데이터 폴더 추가")
        self.files_button = QPushButton("ROOT 파일 추가")
        self.clear_button = QPushButton("목록 비우기")
        self.result_button = QPushButton("저장한 결과 열기")
        for button in (self.folder_button, self.files_button, self.clear_button):
            buttons.addWidget(button)
        buttons.addStretch()
        buttons.addWidget(self.result_button)
        layout.addLayout(buttons)
        self.paths = PathInput()
        layout.addWidget(self.paths)
        self.recursive = QCheckBox("하위 폴더 포함")
        self.recursive.setChecked(True)
        self.refresh_button = QPushButton("새로고침")
        row = QHBoxLayout()
        row.addWidget(self.recursive)
        row.addStretch()
        row.addWidget(self.refresh_button)
        layout.addLayout(row)
        self.metadata = QLineEdit(str(metadata_directory or ""))
        self.metadata.setPlaceholderText(
            "자동 탐색 · 찾지 못한 파일이 있으면 메타데이터 폴더를 지정하세요"
        )
        self.metadata_button = QPushButton("메타데이터 폴더…")
        row = QHBoxLayout()
        row.addWidget(self.metadata_button)
        row.addWidget(self.metadata)
        layout.addLayout(row)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["선택", "파일", "기록 수", "관측 시간 [s]", "메타데이터", "상태"]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 46)
        self.table.setMinimumHeight(180)
        layout.addWidget(self.table, 1)
        self.summary = label("데이터 폴더나 파일을 선택하세요.")
        layout.addWidget(self.summary)
        settings = QGroupBox("분석 설정")
        form = QFormLayout(settings)
        self.dataset_name = QLineEdit()
        self.dataset_name.setPlaceholderText("폴더 이름으로 자동 지정")
        self.mode = QComboBox()
        for text, mode in [
            ("기본 전하·PSD 분석 · 선원 컷 없음", "generic"),
            ("0.6GdLS 선원 기준 · 감마 PSD", "gamma"),
            ("0.6GdLS 선원 기준 · 감마 PSD + delayed L", "gamma_score"),
            ("다른 선원 기준 JSON 사용", "custom_reference"),
            ("저장한 분석 프로필 사용", "profile"),
        ]:
            self.mode.addItem(text, mode)
        self.reference = QLineEdit()
        self.reference_button = QPushButton("기준 파일…")
        reference_row = QHBoxLayout()
        reference_row.addWidget(self.reference)
        reference_row.addWidget(self.reference_button)
        self.mode_note = label()
        form.addRow("분석 이름", self.dataset_name)
        form.addRow("선택 방식", self.mode)
        form.addRow(reference_row)
        form.addRow(self.mode_note)
        self.cut_box = QWidget()
        grid = QGridLayout(self.cut_box)
        self.cuts = {}
        for i, (key, text, value, decimals) in enumerate(
            [
                ("prompt_low", "Prompt charge 하한", 2000, 1),
                ("prompt_high", "Prompt charge 상한", 50000, 1),
                ("delayed_low", "Delayed charge 하한", 2000, 1),
                ("delayed_high", "Delayed charge 상한", 50000, 1),
                ("dt_min_us", "시간차 하한 [μs]", 2.08, 3),
                ("dt_max_us", "시간차 상한 [μs]", 30, 3),
                ("ch2_threshold_adc", "Veto CH2 기준 [ADC]", 30, 1),
                ("ch3_threshold_adc", "Veto CH3 기준 [ADC]", 30, 1),
                ("veto_pre_us", "Veto 이전 [μs]", 20, 3),
                ("veto_post_us", "Veto 이후 [μs]", 200, 3),
            ]
        ):
            field = QDoubleSpinBox()
            field.setDecimals(decimals)
            field.setRange(0, 2_000_000)
            field.setValue(value)
            field.setObjectName(key)
            self.cuts[key] = field
            grid.addWidget(label(text), i // 2, 2 * (i % 2))
            grid.addWidget(field, i // 2, 2 * (i % 2) + 1)
        form.addRow(self.cut_box)
        self.isolated = QCheckBox("고립된 쌍만 선택 · 추가 기록과 사건 공유 제외")
        form.addRow(self.isolated)
        self.output_root = QLineEdit(str(output_root or Path.home() / "IBD-results"))
        self.output_button = QPushButton("저장 위치…")
        row = QHBoxLayout()
        row.addWidget(self.output_root)
        row.addWidget(self.output_button)
        form.addRow(row)
        layout.addWidget(settings)
        footer = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.cancel_button = QPushButton("확인 취소")
        self.cancel_button.setEnabled(False)
        self.start_button = QPushButton("분석 시작")
        self.start_button.setObjectName("start_analysis")
        self.start_button.setEnabled(False)
        footer.addWidget(self.progress, 1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.start_button)
        layout.addLayout(footer)
        self.status = label(
            "지원 입력: 현재 DAQ 형식의 phys_tree, 2 ns·14-bit 음의 펄스, CH0–3 ROOT 파형."
        )
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(400)
        self.debounce.timeout.connect(self.scan)
        self.paths.textChanged.connect(self.invalidate)
        self.metadata.textChanged.connect(self.invalidate)
        self.recursive.toggled.connect(self.invalidate)
        self.table.itemChanged.connect(self.selection_changed)
        self.folder_button.clicked.connect(self.add_folder)
        self.files_button.clicked.connect(self.add_files)
        self.clear_button.clicked.connect(self.paths.clear)
        self.refresh_button.clicked.connect(self.scan)
        self.metadata_button.clicked.connect(
            lambda: self.choose_folder(self.metadata, "측정 메타데이터 폴더")
        )
        self.output_button.clicked.connect(
            lambda: self.choose_folder(self.output_root, "분석 결과 저장 위치")
        )
        self.reference_button.clicked.connect(self.choose_reference)
        self.result_button.clicked.connect(self.open_saved)
        self.start_button.clicked.connect(self.start_analysis)
        self.cancel_button.clicked.connect(self.cancel_task)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.mode_changed()
        if inputs:
            self.paths.add_paths(inputs)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def add_folder(self):
        value = QFileDialog.getExistingDirectory(self, "트럭 데이터 폴더")
        if value:
            self.paths.add_paths([value])

    def add_files(self):
        values, _ = QFileDialog.getOpenFileNames(self, "트럭 ROOT 파일", "", "ROOT (*.root *.ROOT)")
        if values:
            self.paths.add_paths(values)

    def choose_folder(self, field, title):
        value = QFileDialog.getExistingDirectory(self, title, field.text())
        if value:
            field.setText(value)

    def choose_reference(self):
        value, _ = QFileDialog.getOpenFileName(
            self, "선원 기준 또는 분석 프로필", "", "JSON (*.json)"
        )
        if value:
            self.reference.setText(value)

    def mode_changed(self):
        mode = self.mode.currentData()
        custom = mode in ("custom_reference", "profile")
        self.reference.setVisible(custom)
        self.reference_button.setVisible(custom)
        self.cut_box.setEnabled(mode != "profile")
        self.isolated.setEnabled(mode != "profile")
        notes = {
            "generic": (
                "Charge와 PSD를 계산합니다. 아래 값은 편집 가능한 탐색 기본값이며 "
                "특정 선원의 기준을 적용하지 않습니다."
            ),
            "gamma": (
                "현재 0.6GdLS 선원 측정과 같은 검출기·gain 조건에 적용하는 감마 PSD 기준입니다."
            ),
            "gamma_score": (
                "현재 0.6GdLS의 경험적 선원 기준입니다. "
                "L은 IBD 확률이 아니며 낮은 전하 경계를 만들 수 있습니다."
            ),
            "custom_reference": (
                "선택한 선원 기준을 사용합니다. 검출기 조건과 전하·PSD 정의가 맞아야 합니다."
            ),
            "profile": (
                "선택한 프로필의 모든 컷을 사용합니다. "
                "이전에 열었던 결과의 설정을 자동으로 가져오지 않습니다."
            ),
        }
        self.mode_note.setText(notes[mode])

    def invalidate(self, *_):
        self.start_button.setEnabled(False)
        self.rows = []
        self.table.setRowCount(0)
        if self.task_kind == "scan":
            self.cancel_task()
        self.debounce.start()

    def scan(self):
        self.debounce.stop()
        if self.task is not None:
            return
        self.rows = []
        self.table.setRowCount(0)
        self.start_button.setEnabled(False)
        if not self.paths.paths():
            self.summary.setText("데이터 폴더나 파일을 선택하세요.")
            return
        self.start_button.setEnabled(False)
        self.summary.setText("파일과 메타데이터를 확인하고 있습니다…")
        self.task = ProcessTask(
            scan_inputs,
            self.paths.paths(),
            recursive=self.recursive.isChecked(),
            metadata_directory=self.metadata.text().strip() or None,
        )
        self.task_kind = "scan"
        self.set_busy(True)

    def set_busy(self, busy):
        self.progress.setRange(0, 0 if busy else 1)
        self.cancel_button.setEnabled(busy)
        self.refresh_button.setEnabled(not busy)
        preparing = busy and self.task_kind == "prepare"
        for widget in (
            self.paths,
            self.metadata,
            self.recursive,
            self.folder_button,
            self.files_button,
            self.clear_button,
            self.metadata_button,
            self.mode,
            self.reference,
            self.reference_button,
            self.dataset_name,
            self.output_root,
            self.output_button,
            self.cut_box,
            self.isolated,
            self.table,
        ):
            widget.setEnabled(not preparing)
        self.result_button.setEnabled(not busy)
        if not busy:
            self.mode_changed()

    def scan_ready(self, value):
        self.rows = value["rows"]
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            checkbox = QTableWidgetItem()
            checkbox.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            checkbox.setCheckState(
                Qt.CheckState.Checked if row["status"] == "ready" else Qt.CheckState.Unchecked
            )
            if row["status"] != "ready":
                checkbox.setFlags(Qt.ItemFlag.NoItemFlags)
            self.table.setItem(i, 0, checkbox)
            values = [
                row["name"],
                f"{row['entries']:,}" if row["entries"] is not None else "—",
                f"{row['elapsed_s']:.1f}" if row["elapsed_s"] is not None else "—",
                row["metadata_origin"] or "—",
                row["reason"],
            ]
            for j, text in enumerate(values, 1):
                cell = QTableWidgetItem(text)
                cell.setToolTip(row["path"] if j == 1 else text)
                self.table.setItem(i, j, cell)
        self.table.blockSignals(False)
        self.status.setText(
            "수집 중이거나 형식·메타데이터를 확인하지 못한 파일은 체크되지 않습니다. "
            "상태 열에서 이유를 확인하세요."
        )
        self.selection_changed()

    def selected_rows(self):
        return [
            row
            for i, row in enumerate(self.rows)
            if row["status"] == "ready"
            and self.table.item(i, 0).checkState() == Qt.CheckState.Checked
        ]

    def selection_changed(self, *_):
        selected = self.selected_rows()
        invalid = sum(row["status"] != "ready" for row in self.rows)
        self.summary.setText(
            f"발견 {len(self.rows)}개 · 선택 {len(selected)}개 · 확인 필요 {invalid}개 · "
            f"선택 기록 {sum(r['entries'] for r in selected):,}건"
        )
        self.start_button.setEnabled(bool(selected) and self.task is None)

    def request(self):
        label_text = self.dataset_name.text().strip()
        if not label_text:
            first = Path(self.paths.paths()[0])
            label_text = first.name if first.is_dir() else first.stem
        cuts = {key: field.value() for key, field in self.cuts.items()}
        cuts.update(
            dt_min_ns=round(cuts.pop("dt_min_us") * 1000),
            dt_max_ns=round(cuts.pop("dt_max_us") * 1000),
            veto_pre_ns=round(cuts.pop("veto_pre_us") * 1000),
            veto_post_ns=round(cuts.pop("veto_post_us") * 1000),
        )
        return dict(
            selected=self.selected_rows(),
            inventory=self.rows,
            label=label_text,
            output_root=self.output_root.text().strip(),
            profile_mode=self.mode.currentData(),
            reference_path=self.reference.text().strip(),
            profile_path=self.reference.text().strip(),
            metadata_directory=self.metadata.text().strip() or None,
            cuts=cuts,
            isolated=self.isolated.isChecked(),
        )

    def start_analysis(self):
        if self.task is not None:
            return
        try:
            request = self.request()
            if not request["output_root"]:
                raise ValueError("저장 위치를 지정하세요")
            if not request["selected"]:
                raise ValueError("분석할 파일을 선택하세요")
            profile_for_request(request)
        except (ValueError, OSError, KeyError) as error:
            self.status.setText(str(error))
            return
        self.debounce.stop()
        self.task = ProcessTask(prepare_analysis, request)
        self.task_kind = "prepare"
        self.start_button.setEnabled(False)
        self.set_busy(True)
        self.status.setText(
            "선택한 원본 파일의 무결성과 전체 시간 기록을 검증하고 분석을 준비합니다…"
        )

    def analysis_ready(self, value):
        from .runtime import ConnectedController, Desktop

        controller = ConnectedController(RunSpec.model_validate(value["spec"]), value["output"])
        desktop = Desktop(controller)
        self.desktops.append(desktop)
        self.hide()
        QTimer.singleShot(0, controller.start)

    def open_saved(self):
        path = QFileDialog.getExistingDirectory(self, "저장한 분석 결과 폴더")
        if path:
            self.open_result(path)

    def open_result(self, path):
        from .runtime import ConnectedController, Desktop

        try:
            spec = RunSpec.read_json(Path(path) / "job.json")
            controller = ConnectedController(spec, Path(path).parent / "new_analysis")
            desktop = Desktop(controller)
            self.desktops.append(desktop)
            controller.reopen(Path(path), adopt=True)
            self.hide()
        except (ValueError, OSError) as error:
            self.status.setText(f"결과를 열 수 없습니다: {error}")

    def poll(self):
        if self.task is None:
            return
        for message in self.task.poll():
            if not message.get("terminal"):
                continue
            task, kind = self.task, self.task_kind
            self.task = self.task_kind = None
            task.close()
            self.set_busy(False)
            if message["state"] == "complete":
                try:
                    (self.scan_ready if kind == "scan" else self.analysis_ready)(message["value"])
                except (ValueError, OSError, KeyError) as error:
                    self.status.setText(str(error))
                    self.selection_changed()
            else:
                self.status.setText(message["message"])
                self.selection_changed()
            break

    def cancel_task(self):
        if self.task is not None:
            self.task.close(timeout=0)
            self.task = self.task_kind = None
        self.set_busy(False)
        self.status.setText("확인을 취소했습니다.")
        self.selection_changed()

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        self.debounce.stop()
        if self.task is not None:
            self.task.close(timeout=0)
            self.task = None

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)
