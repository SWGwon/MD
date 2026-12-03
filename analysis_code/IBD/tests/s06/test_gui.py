"""Offscreen integration tests; desktop smoke has a separate explicit driver."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"

from PySide6.QtCore import Qt, QThread
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ibd_analysis.gui.runtime import ConnectedController, Desktop
from ibd_analysis.gui.viewmodels import CandidateQuery
from ibd_analysis.jobs.pipeline import run_pipeline
from tests.s06.test_pipeline import science


def spin(predicate, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        QTest.qWait(10)
    raise AssertionError("Qt worker delivery timeout")


def test_gui_worker_start_draft_parity_details_and_reopen(spec, tmp_path):
    app = QApplication.instance() or QApplication([])
    controller = ConnectedController(spec, tmp_path / "gui")
    desktop = Desktop(controller)
    details = []
    controller.details_ready.connect(
        lambda *values: details.append((QThread.currentThread(), values))
    )
    try:
        QTest.mouseClick(desktop.window.full_button, Qt.MouseButton.LeftButton)
        assert controller.task.process.pid != os.getpid()
        # Editor stays independent of the worker's immutable input snapshot.
        controller.set_draft(spec.config.validated_replace(dt_min_ns=6000))
        spin(lambda: controller.result_directory is not None and controller.job.state == "complete")
        assert controller.snapshot.result.config == spec.config
        assert controller.draft.dt_min_ns == 6000 and controller.dirty
        assert "이전 설정" in desktop.window.config_state.text()
        spin(lambda: bool(details))
        assert all(thread == app.thread() for thread, _ in details)
        assert details[-1][1][0].lookup.status == "missing"
        cli = tmp_path / "common"
        run_pipeline(spec, cli)
        assert science(cli) == science(controller.result_directory)
        selected = controller.rows.get_rows(0, 1)[0]
        controller.request_query(CandidateQuery(text=selected.pair_id))
        spin(lambda: controller.rows.row_count() == 1)
        assert controller.rows.find_row(selected.pair_id) == 0
        controller.reopen(cli, adopt=True)
        spin(lambda: controller.result_directory == cli and controller.job.state == "complete")
        assert not controller.dirty
    finally:
        controller.close()
        desktop.window.close()
        desktop.window.deleteLater()
        QApplication.processEvents()


def test_gui_cancel_resume(spec, tmp_path):
    app = QApplication.instance() or QApplication([])
    controller = ConnectedController(spec, tmp_path / "resume")
    desktop = Desktop(controller)
    try:
        QTest.mouseClick(desktop.window.full_button, Qt.MouseButton.LeftButton)
        QTest.mouseClick(desktop.window.cancel_button, Qt.MouseButton.LeftButton)
        assert controller.job.state == "cancelling"
        spin(lambda: controller.job.state == "cancelled")
        assert controller.snapshot.result.status != "complete"
        assert desktop.window.resume_button.isEnabled()
        QTest.mouseClick(desktop.window.resume_button, Qt.MouseButton.LeftButton)
        spin(lambda: controller.result_directory is not None and controller.job.state == "complete")
        assert controller.snapshot.result.candidate_count == 4
    finally:
        controller.close()
        desktop.window.close()
        app.processEvents()
