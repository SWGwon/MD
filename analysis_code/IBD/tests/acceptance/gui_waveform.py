"""Actual XCB candidate selection with eight verified source waveform panels."""

import json
import os
import time
from pathlib import Path

import numpy as np


def main():
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from ibd_analysis.gui.runtime import ConnectedController, Desktop
    from ibd_analysis.jobs.spec import RunSpec

    root = Path(__file__).resolve().parents[2]
    base = Path("/home/sgwon/MD/results/ibd/gui/S07")
    evidence = json.loads((root / "docs/validation/S07_candidate_waveform.json").read_text())
    links = json.loads(Path(evidence["binding"]).read_text())
    app = QApplication([])
    controller = ConnectedController(
        RunSpec.read_json(base / "inputs_verified/job_part01.json"),
        base / "unused_gui_output",
        links=links,
    )
    desktop = Desktop(controller)
    details = []
    errors = []
    controller.details_ready.connect(lambda p, d: details.append((p, d)))
    controller.details_failed.connect(errors.append)

    def spin(test):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            app.processEvents()
            if test():
                return
            QTest.qWait(10)
        raise AssertionError((controller.job, errors))

    try:
        controller.reopen(base / "part01_gui_verified_resumed", adopt=True)
        spin(lambda: controller.result_directory is not None and controller.job.state == "complete")
        window = desktop.window
        window.tabs.setCurrentIndex(4)
        window.filter_text.setFocus()
        QTest.keyClicks(window.filter_text, evidence["pair_id"])
        QTest.mouseClick(window.filter_button, Qt.MouseButton.LeftButton)
        spin(lambda: controller.rows.row_count() == 1)
        window.table.selectRow(0)
        spin(
            lambda: any(
                tuple(x.event.source.entry_index for x in pd) == tuple(evidence["entries"])
                for pd in details
            )
        )
        actual = next(
            pd
            for pd in details
            if tuple(x.event.source.entry_index for x in pd) == tuple(evidence["entries"])
        )
        assert all(d.lookup.status == "available" for d in actual), errors
        with np.load(evidence["cache"]["path"]) as f:
            expected = f["waveform"][evidence["cache_row"]]
        for side, d in enumerate(actual):
            np.testing.assert_array_equal(d.waveform, expected[side])
            assert d.event.energy.unit == "ADC_sample"
            assert d.event.source.file_sha256 == evidence["source_sha256"]
        window.tabs.setCurrentIndex(5)
        app.processEvents()
        assert window.grab().save(str(root / "docs/validation/S07_desktop_candidate_waveform.png"))
        for side, panel in enumerate((window.prompt_panel, window.delayed_panel)):
            for ch, channel in enumerate(panel.channels):
                curves = channel.plot.listDataItems()
                assert len(curves) == 1 and not channel.plot.isHidden()
                x, y = curves[0].getData()
                np.testing.assert_array_equal(x, np.arange(1030) * 2)
                np.testing.assert_array_equal(y, expected[side, ch])
        scroll = window.tabs.widget(5)
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        app.processEvents()
        assert window.grab().save(str(root / "docs/validation/S07_desktop_waveform_plots.png"))
        report = dict(
            status="pass",
            platform=app.platformName(),
            display=os.environ.get("DISPLAY"),
            human_manual_input=False,
            pair_id=evidence["pair_id"],
            entries=evidence["entries"],
            waveform_shapes=[list(d.waveform.shape) for d in actual],
            all_samples_exact=True,
            all_eight_plot_curves_exact=True,
            errors=errors,
        )
        (root / "docs/validation/S07_desktop_waveform.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )
    finally:
        controller.close()
        desktop.window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
