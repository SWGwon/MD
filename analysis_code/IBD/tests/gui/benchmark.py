"""Reproducible S05 offscreen visual/virtual-table evidence, never a DAY4 benchmark."""

import argparse
import json
import os
import platform
import resource
import statistics
import sys
from pathlib import Path
from time import perf_counter

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHeaderView, QLabel, QTableView, QVBoxLayout, QWidget
from support import SyntheticRows

from ibd_analysis.gui.fixture import FixtureController, load_fixture
from ibd_analysis.gui.models import CandidateTableModel
from ibd_analysis.gui.window import MainWindow


def peak_mib():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("docs/handoff"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    snapshot = load_fixture(Path(__file__).parents[1] / "fixtures" / "s00")
    start = perf_counter()
    window = MainWindow(FixtureController(snapshot))
    window.show()
    app.processEvents()
    first_window_ms = (perf_counter() - start) * 1000
    screenshots = []
    for i, title in enumerate(
        ("data", "dq", "cuts", "coincidence", "candidates", "details", "jobs")
    ):
        window.tabs.setCurrentIndex(i)
        if i == 1:
            window.dq_table.selectRow(3)
        app.processEvents()
        path = args.output_dir / f"S05_{title}.png"
        assert window.grab().save(str(path))
        screenshots.append(str(path))
    window.tabs.setCurrentIndex(4)
    times = []
    for i in (0, 2, 1, 0, 2):
        start = perf_counter()
        pair = snapshot.result.candidates[i]
        assert window.select_pair_id(pair.pair_id)
        app.processEvents()
        assert window.prompt_panel.current_detail.event.source == pair.prompt
        times.append((perf_counter() - start) * 1000)
    before_index_mib = peak_mib()
    start = perf_counter()
    rows = SyntheticRows(snapshot.result.candidates[2])
    index_ms = (perf_counter() - start) * 1000
    after_index_mib = peak_mib()
    start = perf_counter()
    model = CandidateTableModel(rows, snapshot.result.config_hash, {})
    model_ms = (perf_counter() - start) * 1000
    assert rows.hydrated == 0
    stress = QWidget()
    stress.resize(1420, 740)
    layout = QVBoxLayout(stress)
    layout.addWidget(
        QLabel(
            "S05 합성 부하 시험 · 250,003개 고유 pair ID · 실제 DAY4 결과 아님 · "
            "entry > 2^53 · GUI cache 최대 512행"
        )
    )
    table = QTableView()
    table.setModel(model)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    for column, width in ((0, 260), (2, 190), (3, 190), (5, 290), (6, 290)):
        table.setColumnWidth(column, width)
    layout.addWidget(table)
    stress.show()
    app.processEvents()
    heartbeats = []
    heartbeat = QTimer()
    heartbeat.setInterval(10)
    heartbeat.timeout.connect(lambda: heartbeats.append(perf_counter()))
    heartbeat.start()
    latencies = []
    for row in (
        0,
        127,
        128,
        20_000,
        80_003,
        123_456,
        199_999,
        220_000,
        250_002,
        249_987,
        300_000 % rows.row_count(),
        0,
    ):
        start = perf_counter()
        table.selectRow(row)
        table.scrollTo(model.index(row, 0), QTableView.ScrollHint.PositionAtCenter)
        app.processEvents()
        pair = model.pair_at(row)
        assert pair.pair_id == rows.ids[row]
        assert pair.prompt.entry_index == 2**53 + 101 + 2 * row
        assert rows.find_row(pair.pair_id) == row
        latencies.append((perf_counter() - start) * 1000)
        QTest.qWait(15)
        assert model.cached_row_count <= model.page_size * model.max_pages
    heartbeat.stop()
    table.selectRow(250_002)
    table.scrollToBottom()
    app.processEvents()
    path = args.output_dir / "S05_250k_table.png"
    assert stress.grab().save(str(path))
    screenshots.append(str(path))
    report = {
        "scope": "S05 synthetic GUI only; no real DAY4 processing or physics acceptance",
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "qt_platform": app.platformName(),
        "pyside6": pyside_version,
        "fixture_manifest_hash": snapshot.manifest.fingerprint(),
        "fixture_config_hash": snapshot.result.config_hash,
        "gui_first_show_ms": round(first_window_ms, 3),
        "fixture_selection_and_scalar_display_ms": [round(t, 3) for t in times],
        "unique_stress_rows": rows.row_count(),
        "stress_store_id_index_build_ms": round(index_ms, 3),
        "model_construction_ms": round(model_ms, 3),
        "scroll_and_select_ms": [round(t, 3) for t in latencies],
        "scroll_and_select_median_ms": round(statistics.median(latencies), 3),
        "scroll_and_select_max_ms": round(max(latencies), 3),
        "candidate_objects_hydrated_total": rows.hydrated,
        "model_cached_rows_at_end": model.cached_row_count,
        "model_cache_bound_rows": model.page_size * model.max_pages,
        "max_requested_page_rows": max(n for _, n in rows.requests),
        "page_requests": len(rows.requests),
        "qt_heartbeat_count": len(heartbeats),
        "qt_heartbeat_max_gap_ms": round(
            max(((b - a) * 1000 for a, b in zip(heartbeats, heartbeats[1:])), default=0), 3
        ),
        "process_peak_rss_before_stress_index_mib": round(before_index_mib, 3),
        "process_peak_rss_after_stress_index_mib": round(after_index_mib, 3),
        "process_peak_rss_final_mib": round(peak_mib(), 3),
        "rss_note": "Process high-water mark includes all seven tabs/plots and test ID index; "
        "not backend worker RSS, live RSS, or a memory leak measurement.",
        "screenshots": screenshots,
    }
    assert len(heartbeats) > 0
    (args.output_dir / "S05_benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    stress.close()
    window.close()


if __name__ == "__main__":
    main()
