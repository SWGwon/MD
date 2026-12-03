"""Small display widgets. All plotted measurements arrive in view-model payloads."""

import os

os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGroupBox,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ibd_analysis.contracts import QualityFlag

from .models import flags, number
from .viewmodels import EventDetail, PlotView


def label(text="", *, selectable=True):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def readonly_text(text=""):
    widget = QPlainTextEdit(text)
    widget.setReadOnly(True)
    return widget


def small_table(headers, rows):
    table = QTableWidget(len(rows), len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.verticalHeader().hide()
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.horizontalHeader().setStretchLastSection(True)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            item = QTableWidgetItem(number(value))
            item.setToolTip(number(value))
            table.setItem(i, j, item)
    return table


class ChartPanel(QGroupBox):
    pair_clicked = Signal(str)

    def __init__(self, view: PlotView):
        super().__init__(view.title)
        layout = QVBoxLayout(self)
        self.plot = pg.PlotWidget(background="w")
        self.plot.setMinimumHeight(220)
        self.plot.setLabel("bottom", view.x_label)
        self.plot.setLabel("left", view.y_label)
        self.plot.showGrid(x=True, y=True, alpha=0.16)
        self.plot.addLegend()
        colors = ("#1678aa", "#be652b", "#35805f", "#9d559b", "#546e7a", "#9b8521")
        for i, series in enumerate(view.series):
            scatter = pg.ScatterPlotItem(
                x=series.x,
                y=series.y,
                data=series.pair_ids or None,
                size=8,
                brush=colors[i % len(colors)],
                pen=None,
                name=series.name,
            )
            if series.pair_ids:
                scatter.sigClicked.connect(self._clicked)
            self.plot.addItem(scatter)
        layout.addWidget(self.plot)
        layout.addWidget(label(view.note))

    def _clicked(self, item, points, event):
        if points and points[0].data():
            self.pair_clicked.emit(points[0].data())


class ChannelPanel(QGroupBox):
    def __init__(self, channel):
        super().__init__(f"ch{channel} · {'main' if channel < 2 else 'veto'}")
        self.channel = channel
        layout = QVBoxLayout(self)
        self.scalars = label("사건 선택 대기")
        self.waveform_status = label("이 사건의 파형 미연결")
        self.plot = pg.PlotWidget(background="w")
        self.plot.setMinimumHeight(150)
        self.plot.setLabel("bottom", "waveform local time", units="ns")
        self.plot.setLabel("left", "raw ADC")
        self.plot.hide()
        layout.addWidget(self.scalars)
        layout.addWidget(self.waveform_status)
        layout.addWidget(self.plot)

    def clear(self, message="사건 선택 대기"):
        self.scalars.setText(message)
        self.waveform_status.setText("이 사건의 파형 미연결")
        self.plot.clear()
        self.plot.hide()

    def set_detail(self, detail: EventDetail, config):
        c = detail.event.channels[self.channel]
        lines = [
            f"{c.status} · {c.reason or 'scalar 제공'}",
            f"signed Q: {number(c.charge_adc_sample)} ADC_sample · "
            f"height: {number(c.height_adc)} ADC",
            f"baseline: {number(c.baseline_adc)} ADC · peak: {number(c.peak_time_ns)} ns",
            f"QC: {flags(c.qc_mask, QualityFlag)}",
        ]
        if self.channel >= 2:
            signal = detail.event.veto_signals[self.channel - 2]
            lines.append(
                f"{signal.state} · threshold ≥ {signal.threshold_adc} ADC · {signal.reason}"
            )
        else:
            thresholds = config.quality.main_min_height_adc
            lines.append(
                "main height cut: "
                + (f"≥ {thresholds[self.channel]} ADC" if thresholds else "비활성")
            )
        self.scalars.setText("\n".join(lines))
        self.plot.clear()
        lookup = detail.lookup
        recorded = bool(detail.event.channel_mask & (1 << self.channel))
        if not recorded or c.status == "unobserved":
            self.waveform_status.setText("채널 미관측 · 0을 무신호/파형으로 표시하지 않음")
            self.plot.hide()
            return
        if detail.waveform is None:
            message = (
                "파형 연결됨 · 검증된 samples 전달 대기"
                if lookup.status == "available"
                else f"이 사건의 파형 미연결 · {lookup.status} · {lookup.reason}"
            )
            self.waveform_status.setText(message)
            self.plot.hide()
            return
        self.waveform_status.setText(
            f"{lookup.kind} · {lookup.lookup_id}\n"
            "baseline 점선 · peak 수직선 · "
            f"적분창 음영 -20 ≤ t − t_peak < +{200 if config.waveform else 40} ns · threshold 점선"
        )
        self.plot.show()
        t = np.arange(detail.event.record_length_samples) * config.dsp.sample_period_ns
        self.plot.plot(t, detail.waveform[self.channel], pen=pg.mkPen("#166d9a", width=1))
        if c.baseline_adc is not None:
            self.plot.addItem(
                pg.InfiniteLine(
                    c.baseline_adc, angle=0, pen=pg.mkPen("#596777", style=Qt.PenStyle.DashLine)
                )
            )
            threshold = (
                detail.event.veto_signals[self.channel - 2].threshold_adc
                if self.channel >= 2
                else (
                    config.quality.main_min_height_adc[self.channel]
                    if config.quality.main_min_height_adc
                    else None
                )
            )
            if threshold is not None:
                self.plot.addItem(
                    pg.InfiniteLine(
                        c.baseline_adc - threshold,
                        angle=0,
                        pen=pg.mkPen("#b75b25", style=Qt.PenStyle.DashLine),
                    )
                )
        if c.peak_time_ns is not None:
            self.plot.addItem(pg.InfiniteLine(c.peak_time_ns, pen="#98518b"))
            self.plot.addItem(
                pg.LinearRegionItem(
                    (
                        c.peak_time_ns + config.dsp.gate_start_ns,
                        c.peak_time_ns + (config.waveform or config.dsp).gate_stop_ns,
                    ),
                    movable=False,
                    brush=(88, 145, 190, 35),
                    pen=None,
                )
            )
        if self.channel >= 2:
            for peak in detail.event.veto_signals[self.channel - 2].pulse_peak_times_ns:
                self.plot.addItem(pg.InfiniteLine(peak, pen="#c65338"))


class EventPanel(QGroupBox):
    def __init__(self, title, manifest, config):
        super().__init__(title)
        self.manifest, self.config = manifest, config
        self.current_detail = None
        layout = QVBoxLayout(self)
        self.source = label("사건 선택 대기")
        self.summary = label()
        self.channels = [ChannelPanel(ch) for ch in range(4)]
        layout.addWidget(self.source)
        layout.addWidget(self.summary)
        for panel in self.channels:
            layout.addWidget(panel)

    def clear(self, message="사건 선택 대기"):
        self.current_detail = None
        self.source.setText(message)
        self.summary.clear()
        for panel in self.channels:
            panel.clear(message)

    def set_detail(self, detail: EventDetail):
        self.current_detail = detail
        event = detail.event
        source = event.source
        source_file = next(f for f in self.manifest.files if f.file_id == source.file_id)
        self.source.setText(
            f"{source.source_id}\n{source_file.input_fingerprint.path}\n"
            f"part{source_file.part:02d} · {source.tree_name};{source.tree_cycle} · "
            f"entry {source.entry_index} · EventID {event.event_id}\n"
            f"TTT {event.ttt} (8 ns/count, 관측 해상도 16 ns) · local {event.local_ns} ns\n"
            f"source SHA256 {source.file_sha256}"
        )
        self.summary.setText(
            f"ch2 OR ch3 = {detail.tag.state} · {detail.tag.history_scope} · "
            f"context {detail.tag.context}\n"
            f"energy {number(event.energy.value)} {event.energy.unit} / {event.energy.status}\n"
            f"교정 ID {event.calibration_id or '없음 (ADC charge)'} · "
            f"비대칭 {number(event.asymmetry)} · "
            f"main peak 차 {number(event.main_peak_difference_ns)} ns\n"
            f"main QC {flags(event.main_quality_mask, QualityFlag)} · "
            f"{'; '.join(event.invalid_reasons)}\n"
            + (
                "PSD = mean(1 − Q40/Q220) · charge = √(Q0_220 Q1_220)"
                if self.config.waveform
                else "PSD 없음 (ShortCharge alias)"
            )
            + " · PulseStart는 peak 시각"
        )
        for panel in self.channels:
            panel.set_detail(detail, self.config)
