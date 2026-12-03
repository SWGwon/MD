"""A guided plot browser; event aggregation is done in the result worker."""

from datetime import datetime
from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ibd_analysis.reporting.diagnostic_figures import draw_document, export_document, plot_document
from ibd_analysis.reporting.diagnostics import GUIDES

from .widgets import label


class AnalysisPlotsPanel(QWidget):
    def __init__(self, catalog=None, *, allow_expand=True):
        super().__init__()
        self.catalog = catalog
        self._plot_key = None
        self._log_by_plot = {}
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                "그래프를 선택하면 자동으로 생성합니다. Prompt는 첫 번째 사건, "
                "delayed는 그 뒤의 두 번째 사건입니다. 아래 설명부터 읽어 보세요."
            )
        )
        controls = QHBoxLayout()
        self.selector = QComboBox()
        self.selector.setMinimumWidth(290)
        for key, (title, _, _) in GUIDES.items():
            self.selector.addItem(title, key)
        self.bins = QComboBox()
        for n in (20, 40, 80):
            self.bins.addItem(f"{n}개 구간", n)
        self.bins.setCurrentIndex(2)
        self.bins.setToolTip("그림의 구간 수만 바꿉니다. 분석 선택과 후보 수는 바뀌지 않습니다.")
        self.log = QCheckBox("로그 표시")
        self.log.setToolTip("1차원은 세로축, 2차원은 색 농도. 차이 그래프는 항상 선형입니다.")
        for widget in (self.selector, self.bins, self.log):
            controls.addWidget(widget)
        controls.addStretch()
        if allow_expand:
            expand = QPushButton("그래프 크게 보기")
            expand.clicked.connect(self._expand)
            controls.addWidget(expand)
        layout.addLayout(controls)
        self.question = label()
        self.question.setStyleSheet("font-size: 15px; font-weight: 600; color: #164f72;")
        self.guide = label()
        self.scope = label()
        self.scope.setStyleSheet("background: #e3eef7; padding: 8px; border-radius: 4px;")
        self.state = label()
        layout.addWidget(self.question)
        layout.addWidget(self.guide)
        layout.addWidget(self.scope)
        layout.addWidget(self.state)
        self.figure = Figure(figsize=(11, 7), facecolor="white")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumHeight(470)
        self.toolbar = NavigationToolbar2QT(self.canvas, self, coordinates=True)
        # The dedicated export keeps figure + exact values + provenance together.
        for action in self.toolbar.actions():
            if action.text() == "Save":
                self.toolbar.removeAction(action)
        self.toolbar.setToolTip("돋보기: 구간 확대 · 손: 이동 · 집: 전체 범위 복원")
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, 1)
        self.save_button = QPushButton("현재 그래프 저장 · PNG / PDF / CSV / JSON")
        self.save_button.setToolTip("선택한 구간 수와 로그 표시로 전체 범위를 저장합니다.")
        self.save_button.clicked.connect(self._save_dialog)
        layout.addWidget(self.save_button)
        self.save_status = label()
        layout.addWidget(self.save_status)
        self.selector.currentIndexChanged.connect(self.refresh)
        self.bins.currentIndexChanged.connect(self.refresh)
        self.log.toggled.connect(self._change_log)
        self.refresh()

    def _change_log(self, checked):
        self._log_by_plot[self.selector.currentData()] = checked
        self.refresh()

    def _expand(self):
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("IBD · 분석 그래프")
        dialog.resize(1220, 920)
        layout = QVBoxLayout(dialog)
        panel = AnalysisPlotsPanel(self.catalog, allow_expand=False)
        panel.selector.setCurrentIndex(self.selector.currentIndex())
        panel.bins.setCurrentIndex(self.bins.currentIndex())
        panel.log.setChecked(self.log.isChecked())
        layout.addWidget(panel)
        dialog.show()
        return dialog

    def refresh(self):
        self.document = plot_document(
            self.catalog, self.selector.currentData(), self.bins.currentData()
        )
        doc = self.document
        if self._plot_key != doc["key"]:
            self._plot_key = doc["key"]
            self.log.blockSignals(True)
            self.log.setChecked(self._log_by_plot.get(doc["key"], doc.get("log_default", False)))
            self.log.blockSignals(False)
        self.question.setText(doc["question"])
        self.guide.setText(doc["guide"])
        available = doc["available"]
        histogram = any(p["kind"] in ("hist", "heatmap") for p in doc["panels"])
        self.bins.setEnabled(available and histogram)
        self.log.setEnabled(available and self.selector.currentData() != "cutflow")
        self.save_button.setEnabled(available)
        self.canvas.setVisible(available)
        self.toolbar.setVisible(available)
        self.save_status.clear()
        self.state.setText("" if available else doc["reason"])
        if self.catalog:
            c = self.catalog
            cfg = c["config"]
            unit = cfg["prompt"]["unit"]
            scope = (
                f"저장된 결과 전체 · {len(c['parts'])}개 part · "
                f"통과 후보 {c['accepted_count']:,}쌍\n"
                f"{cfg['prompt']['low']:g} ≤ Prompt < {cfg['prompt']['high']:g} {unit} · "
                f"{cfg['delayed']['low']:g} ≤ Delayed < {cfg['delayed']['high']:g} "
                f"{cfg['delayed']['unit']} · "
                f"{cfg['dt_min_ns'] / 1000:g} ≤ Δt < {cfg['dt_max_ns'] / 1000:g} μs\n"
                "후보표 검색·정렬과 독립적이며, 실행 전 편집한 cut은 반영하지 않습니다."
            )
            if doc["key"] == "pd_time_only":
                totals = doc.get("population_counts")
                scope = (
                    f"저장된 결과 전체 · {len(c['parts'])}개 part · 시간 조건만 적용\n"
                    f"{cfg['dt_min_ns'] / 1000:g} ≤ Δt < {cfg['dt_max_ns'] / 1000:g} μs · "
                    "x·y 표시 범위 0–100,000 ADC_sample\n"
                    "전하·품질·교정·veto·관측 context·다중·공유사건 컷 미적용"
                )
                if totals:
                    scope += (
                        f"\n전체 시간쌍 {totals['generated']:,} · "
                        f"그림에 표시 {totals['plotted']:,} · "
                        f"전하값 누락 {totals['missing']:,} · 표시 범위 밖 {totals['outside']:,}"
                    )
            if c["result_kind"] == "synthetic_fixture":
                scope = "개발용 합성 데이터 · 실제 측정 결과 아님\n" + scope
            self.scope.setText(scope)
            self.scope.setToolTip(f"결과 설정 SHA256: {c['config_hash']}\n{c['source_directory']}")
            missing = sum(doc["missing"].values()) + sum(doc["outside"].values())
            if missing:
                self.state.setText(
                    "일부 관측값이 없거나 표시 범위 밖입니다. "
                    "저장 JSON의 missing/outside를 확인하세요."
                )
        else:
            self.scope.setText(
                "완료된 분석 결과가 필요합니다. 개발 fixture의 샘플을 전체 분포로 쓰지 않습니다."
            )
        if available:
            draw_document(self.figure, doc, log=self.log.isChecked())
            self.toolbar.update()
            self.canvas.draw_idle()

    def save_to(self, directory):
        output = export_document(self.document, directory, log=self.log.isChecked())
        self.save_status.setText(f"저장 완료: {output}\n그림은 전체 표시 범위로 저장됩니다.")
        return output

    def _save_dialog(self):
        directory = QFileDialog.getExistingDirectory(self, "그래프를 저장할 상위 폴더 선택")
        if not directory:
            return
        name = f"ibd_plot_{self.document['key']}_{datetime.now():%Y%m%d_%H%M%S_%f}"
        try:
            self.save_to(Path(directory) / name)
        except (OSError, ValueError) as exc:
            self.save_status.setText(f"그래프 저장 실패: {exc}")
