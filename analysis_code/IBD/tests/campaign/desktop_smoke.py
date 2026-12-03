"""Installed/native Qt verification; outputs screenshots and checks, never modifies inputs."""

import argparse
import json
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--day4", type=Path, required=True)
    parser.add_argument("--psd", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    import ibd_analysis
    from ibd_analysis.campaign.models import Campaign
    from ibd_analysis.gui.campaign import CampaignSession, CampaignWindow
    from ibd_analysis.gui.runtime import ConnectedController, Desktop
    from ibd_analysis.jobs.spec import RunSpec

    assert "site-packages" in ibd_analysis.__file__, ibd_analysis.__file__
    app = QApplication([])
    app.setStyle("Fusion")
    args.output.mkdir(parents=True, exist_ok=False)
    project = Campaign.load(args.project)
    controller = ConnectedController(
        RunSpec.read_json(args.day4 / "job.json"), args.output / "not-executed"
    )
    controller.campaign_project = project
    controller.campaign_path = str(args.project.resolve())
    desktop = Desktop(controller)
    controller.reopen(args.day4)
    session = None
    try:
        deadline = time.monotonic() + 180
        while controller.result_directory is None:
            app.processEvents()
            if controller.job.state == "failed":
                raise AssertionError(controller.job.message)
            if time.monotonic() > deadline:
                raise TimeoutError("DAY4 result opening timed out")
            time.sleep(0.01)
        assert controller.snapshot.result.candidate_count == 207215
        assert desktop.window.tabs.count() == 9
        desktop.window.tabs.setCurrentIndex(8)
        QTest.qWait(300)
        desktop.window.grab().save(str(args.output / "day4_field_registration.png"))
        session = CampaignSession(project, str(args.project.resolve()))
        field = CampaignWindow(session)
        field.show()
        field.panel.pages.setCurrentIndex(2)
        expected = [
            json.loads((args.psd / f"{run}.json").read_text())
            for run in ("Cf_centre", "Co60_centre")
        ]
        field.panel.runs.setCurrentIndex(field.panel.runs.findData("Cf_centre"))
        field.panel.psd_other.setCurrentIndex(field.panel.psd_other.findData("Co60_centre"))
        field.panel.run_psd()
        deadline = time.monotonic() + 180
        while field.panel.busy:
            app.processEvents()
            if time.monotonic() > deadline:
                raise TimeoutError("GUI PSD worker timed out")
            time.sleep(0.01)
        documents = field.panel.documents
        assert documents, field.panel.status.text()
        assert [d["rows"] for d in documents] == [d["rows"] for d in expected]
        QTest.qWait(300)
        scroll = field.centralWidget()
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        QTest.qWait(200)
        field.grab().save(str(args.output / "source_psd_desktop.png"))
        checks = {
            "version": ibd_analysis.__version__,
            "package": ibd_analysis.__file__,
            "qt_platform": app.platformName(),
            "day4_candidates": controller.snapshot.result.candidate_count,
            "tabs": desktop.window.tabs.count(),
            "source_runs": len(project.runs),
            "psd_selected_records": {d["context"]["run_id"]: len(d["rows"]) for d in documents},
            "standalone_without_day4": not hasattr(session, "spec"),
            "gui_psd_worker_matches_cli_rows": True,
        }
        (args.output / "checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=2))
        print(json.dumps(checks, ensure_ascii=False), flush=True)
        field.close()
    finally:
        if session:
            session.close()
        controller.close()
        desktop.window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
