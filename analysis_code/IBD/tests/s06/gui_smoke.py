"""Actual Qt input smoke and heartbeat measurement. Desktop/offscreen are explicit."""

import argparse
import json
import os
import resource
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--platform", choices=("desktop", "offscreen"), required=True)
    parser.add_argument("--cancel-stage")
    parser.add_argument("--reopen", type=Path)
    args = parser.parse_args()
    if args.platform == "offscreen":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    else:
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    from PySide6.QtCore import Qt, QThread, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from ibd_analysis.gui.runtime import ConnectedController, Desktop
    from ibd_analysis.io.cache import atomic_json
    from ibd_analysis.jobs.spec import RunSpec

    app = QApplication([])
    app.setStyle("Fusion")
    spec = RunSpec.read_json(args.job)
    controller = ConnectedController(spec, args.output)
    desktop = Desktop(controller)
    args.evidence.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    previous = started
    intervals, work_intervals, states, errors, details = [], [], [], [], []
    metrics = {
        "platform": app.platformName(),
        "display": os.environ.get("DISPLAY"),
        "input_method": "QTest mouse/key events on actual Qt widgets",
        "manual_human_input_tested": False,
        "config_hash": spec.config.fingerprint(),
        "parts": list(spec.parts),
        "job_identity": spec.identity(),
    }
    cancel_sent = False
    smoke_started = False
    resumed = False

    def heartbeat():
        nonlocal previous
        now = time.perf_counter()
        interval = (now - previous) * 1000
        intervals.append(interval)
        if controller.task is not None:
            work_intervals.append(interval)
        previous = now

    def on_details(prompt, delayed):
        details.append(
            {
                "main_thread": QThread.currentThread() == app.thread(),
                "prompt_source": prompt.event.source.source_id,
                "delayed_source": delayed.event.source.source_id,
                "prompt_waveform": prompt.lookup.status,
                "delayed_waveform": delayed.lookup.status,
            }
        )

    controller.details_ready.connect(on_details)
    controller.details_failed.connect(errors.append)

    def state_changed(job):
        nonlocal cancel_sent, resumed
        states.append(
            {
                "seconds": time.perf_counter() - started,
                "state": job.state,
                "stage": job.stage,
                "completed": job.completed,
                "message": job.message,
            }
        )
        print(json.dumps(states[-1], ensure_ascii=False), flush=True)
        if args.cancel_stage == job.stage and not cancel_sent and job.state == "running":
            cancel_sent = True
            tick = time.perf_counter()
            QTest.mouseClick(desktop.window.cancel_button, Qt.MouseButton.LeftButton)
            metrics["cancel_ui_ack_ms"] = (time.perf_counter() - tick) * 1000
        elif job.state == "cancelled":
            assert not args.output.exists()
            assert controller.snapshot.result.status != "complete"
            resumed = True
            QTimer.singleShot(
                50,
                lambda: QTest.mouseClick(desktop.window.resume_button, Qt.MouseButton.LeftButton),
            )
        elif job.state == "failed":
            errors.append(job.message)
            QTimer.singleShot(0, finish)

    controller.job_changed.connect(state_changed)

    def capture(name):
        app.processEvents()
        assert desktop.window.grab().save(str(args.evidence / name))

    def exercise():
        try:
            window = desktop.window
            metrics["analysis_and_reopen_seconds"] = time.perf_counter() - started
            metrics["candidate_count"] = controller.rows.row_count()
            for tab in range(window.tabs.count()):
                QTest.mouseClick(
                    window.tabs.tabBar(),
                    Qt.MouseButton.LeftButton,
                    pos=window.tabs.tabBar().tabRect(tab).center(),
                )
                QTest.qWait(60)
                capture(f"tab{tab}.png")
            if controller.rows.row_count():
                window.tabs.setCurrentIndex(4)
                count = controller.rows.row_count()
                timings = []
                for row in (0, count // 2, count - 1):
                    tick = time.perf_counter()
                    window.table.scrollTo(window.model.index(row, 0))
                    window.table.selectRow(row)
                    QTest.qWait(30)
                    timings.append((time.perf_counter() - tick) * 1000)
                metrics["scroll_select_ms"] = timings
                selected = controller.selected_pair
                deadline = time.perf_counter() + 15
                while time.perf_counter() < deadline and not any(
                    d["prompt_source"] == selected.prompt.source_id for d in details
                ):
                    QTest.qWait(20)
                assert any(d["prompt_source"] == selected.prompt.source_id for d in details), errors
                window.tabs.setCurrentIndex(5)
                capture("selected_detail.png")
                window.tabs.setCurrentIndex(4)
                window.filter_text.setFocus()
                QTest.keyClicks(window.filter_text, selected.pair_id)
                QTest.mouseClick(window.filter_button, Qt.MouseButton.LeftButton)
                deadline = time.perf_counter() + 15
                while time.perf_counter() < deadline and controller.rows.row_count() != 1:
                    QTest.qWait(20)
                assert controller.rows.row_count() == 1
                assert controller.rows.find_row(selected.pair_id) == 0
                capture("filtered_candidate.png")
                metrics["stable_id_filter"] = selected.pair_id
            if controller.snapshot.diagnostics:
                window.tabs.setCurrentIndex(1)
                window.dq_table.selectRow(0)
                QTest.qWait(60)
                capture("verified_waveform.png")
                assert window.dq_inspector.grab().save(
                    str(args.evidence / "four_channel_waveform.png")
                )
                for channel, card in enumerate(window.dq_inspector.channels):
                    if card.plot.isVisible():
                        window.tabs.widget(1).ensureWidgetVisible(card.plot)
                        QTest.qWait(50)
                        capture(f"visible_waveform_ch{channel}.png")
                metrics["diagnostic_waveforms"] = [
                    d.lookup.status for d in controller.snapshot.diagnostics
                ]
            assert all(d["main_thread"] for d in details)
            metrics["status"] = "passed"
        except BaseException as exc:
            import traceback

            errors.append(str(exc) + "\n" + traceback.format_exc())
        finish()

    def monitor():
        nonlocal smoke_started
        if controller.job.state == "complete" and controller.result_directory and not smoke_started:
            smoke_started = True
            QTimer.singleShot(100, exercise)
        if time.perf_counter() - started > 3600:
            errors.append("one-hour smoke timeout")
            finish()

    def finish():
        metrics.update(
            wall_seconds=time.perf_counter() - started,
            peak_gui_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
            heartbeat_count=len(intervals),
            max_heartbeat_ms=max(intervals, default=0),
            max_heartbeat_during_analysis_ms=max(work_intervals, default=0),
            heartbeat_during_analysis_count=len(work_intervals),
            cancelled_and_resumed=resumed,
            errors=errors,
            details=details,
            states=states,
        )
        if errors:
            metrics["status"] = "failed"
        atomic_json(args.evidence / "smoke.json", metrics)
        controller.close()
        app.exit(0 if not errors else 1)

    beat = QTimer()
    beat.timeout.connect(heartbeat)
    beat.start(20)
    check = QTimer()
    check.timeout.connect(monitor)
    check.start(50)
    if args.reopen:
        QTimer.singleShot(100, lambda: controller.reopen(args.reopen, adopt=True))
    else:
        QTimer.singleShot(
            100, lambda: QTest.mouseClick(desktop.window.full_button, Qt.MouseButton.LeftButton)
        )
    code = app.exec()
    controller.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
