"""S08 Qt workflow evidence on real DAY4; explicit XCB/offscreen choice."""

import argparse
import json
import multiprocessing as mp
import os
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", choices=["xcb", "offscreen"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--reopen", type=Path)
    args = parser.parse_args()
    os.environ["QT_QPA_PLATFORM"] = args.platform
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

    from ibd_analysis.gui.runtime import ConnectedController, Desktop
    from ibd_analysis.jobs.spec import RunSpec

    args.evidence.mkdir(parents=True, exist_ok=False)
    spec = RunSpec.read_json("/home/sgwon/MD/results/ibd/gui/S07/inputs_verified/job_part01.json")
    app = QApplication([])
    app.setStyle("Fusion")
    controller = ConnectedController(spec, args.output)
    desktop = Desktop(controller)
    states, details, errors = [], [], []
    controller.job_changed.connect(
        lambda j: states.append({"state": j.state, "stage": j.stage, "message": j.message})
    )
    controller.details_failed.connect(errors.append)
    controller.details_ready.connect(
        lambda p, d: details.append(
            {
                "prompt": p.event.source.source_id,
                "delayed": d.event.source.source_id,
                "waveforms": [p.lookup.status, d.lookup.status],
            }
        )
    )
    evidence = {
        "platform": app.platformName(),
        "display": os.environ.get("DISPLAY"),
        "input": "QTest actual widgets; deterministic file/part dialogs",
        "manual_human_input": False,
        "package": __import__("ibd_analysis").__file__,
    }

    def wait(predicate, seconds=600):
        start = time.monotonic()
        while not predicate():
            QTest.qWait(25)
            if controller.job.state == "failed":
                raise AssertionError(controller.job.message)
            if time.monotonic() - start > seconds:
                raise AssertionError("GUI workflow timeout")

    def ready():
        wait(lambda: controller.job.state == "complete" and controller.result_directory is not None)

    def capture(name):
        QTest.qWait(100)
        assert desktop.window.grab().save(str(args.evidence / f"{name}.png"))

    try:
        if args.reopen:
            controller.reopen(args.reopen, adopt=True)
            ready()
        else:
            # Real folder metadata inspection through the same action as the GUI button.
            QFileDialog.getExistingDirectory = lambda *a, **k: "/home/sgwon/MD/data/field_test/DAY4"
            controller.request_action("open_dataset")
            wait(lambda: controller.job.stage == "ready")
            assert len(controller.spec.manifest.files) == 58
            assert sum(f.entry_count for f in controller.spec.manifest.files) == 31336798
            evidence["loaded_metadata"] = {
                "files": 58,
                "entries": 31336798,
                "elapsed_ns": sum(s.elapsed_ns for s in controller.spec.manifest.segments),
            }
            capture("01_inventory")
            QInputDialog.getText = lambda *a, **k: ("1", True)
            controller.request_action("scope")
            assert controller.spec.parts == (1,)
            assert controller.draft.veto.mode == "recorded_peak_or"
            assert controller.draft.prompt.unit == "ADC_sample"
            for tab in (1, 2):
                desktop.window.tabs.setCurrentIndex(tab)
                capture(f"02_dq_units_{tab}")
            QTest.mouseClick(desktop.window.preview_button, Qt.MouseButton.LeftButton)
            ready()
            evidence["preview"] = {
                "directory": str(controller.result_directory),
                "candidates": controller.snapshot.result.candidate_count,
            }
            assert controller.snapshot.result.status == "preview"
            QTest.mouseClick(desktop.window.full_button, Qt.MouseButton.LeftButton)
            ready()
            evidence["full"] = {
                "directory": str(controller.result_directory),
                "candidates": controller.snapshot.result.candidate_count,
            }
            assert controller.snapshot.result.status == "complete"

        for tab in range(desktop.window.tabs.count()):
            desktop.window.tabs.setCurrentIndex(tab)
            capture(f"03_result_tab{tab}")
        before = controller.snapshot.result.model_dump(mode="json")
        assert before["candidate_count"] > 0
        desktop.window.tabs.setCurrentIndex(4)
        desktop.window.table.selectRow(0)
        wait(lambda: bool(details), seconds=30)
        selected = controller.selected_pair
        assert details[-1]["prompt"] == selected.prompt.source_id
        assert details[-1]["delayed"] == selected.delayed.source_id
        desktop.window.tabs.setCurrentIndex(5)
        capture("04_detail")
        evidence["details"] = details
        evidence["candidate_count"] = before["candidate_count"]
        evidence["result"] = before
        if not args.reopen:
            # Export after filter and draft edit must retain saved full rows/config.
            desktop.window.tabs.setCurrentIndex(4)
            desktop.window.filter_text.setText(selected.pair_id)
            QTest.mouseClick(desktop.window.filter_button, Qt.MouseButton.LeftButton)
            wait(lambda: controller.rows.row_count() == 1, seconds=30)
            controller.draft = controller.draft.validated_replace(profile_name="S08 unsaved edit")
            controller.draft_changed.emit()
            target = args.output.parent / "part01_gui_export"
            QFileDialog.getSaveFileName = lambda *a, **k: (str(target), "")
            desktop.window.tabs.setCurrentIndex(6)
            QTest.mouseClick(desktop.window.export_button, Qt.MouseButton.LeftButton)
            wait(lambda: controller.job.state == "complete" and controller.job.stage == "export")
            capture("05_export_complete")
            assert json.loads((target / "result.json").read_text()) == before
            assert json.loads((target / "export.json").read_text())["candidate_count"] > 1
            evidence["export"] = str(target)
            QFileDialog.getExistingDirectory = lambda *a, **k: str(target)
            controller.request_action("reopen")
            ready()
            assert controller.snapshot.result.model_dump(mode="json") == before
            assert controller.draft.profile_name != "S08 unsaved edit"
            capture("06_reopened_export")
        assert not errors, errors
        evidence["status"] = "pass"
    except BaseException:
        import traceback

        evidence["status"] = "fail"
        evidence["traceback"] = traceback.format_exc()
    finally:
        controller.close()
        desktop.window.close()
        QTest.qWait(100)
        evidence.update(
            states=states, errors=errors, active_children=[p.pid for p in mp.active_children()]
        )
        if evidence["active_children"]:
            evidence["status"] = "fail"
        (args.evidence / "evidence.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2)
        )
    print(
        json.dumps({k: evidence[k] for k in ("status", "platform", "active_children")}), flush=True
    )
    return 0 if evidence["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
