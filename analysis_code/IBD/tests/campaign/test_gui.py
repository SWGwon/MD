from ibd_analysis.campaign.models import Campaign, DetectorConfiguration
from ibd_analysis.gui.campaign import DETECTOR_FIELDS, CampaignPanel, FormDialog, RunDialog
from ibd_analysis.gui.fixture import FixtureController, load_fixture

from .test_campaign import project_for


def test_forms_preserve_unknowns_and_explicit_zero(app):
    dialog = FormDialog("Test detector", DetectorConfiguration, DETECTOR_FIELDS)
    dialog.editors["configuration_id"].setText("upgrade-1")
    dialog.editors["label"].setText("Upgrade")
    dialog.editors["din_percent"].setText("0")
    dialog.accept()
    assert dialog.result_model.gd_percent is None
    assert dialog.result_model.din_percent == 0
    dialog.close()


def test_run_form_retains_roles_paths_and_order(app, tmp_path):
    project = project_for([tmp_path / "Cf.root"], "source")
    dialog = RunDialog(project, project.runs[0])
    dialog.accept()
    assert dialog.result_model == project.runs[0]
    dialog.close()


def test_campaign_panel_project_state_and_empty_graphs(app):
    from pathlib import Path

    controller = FixtureController(load_fixture(Path(__file__).parents[1] / "fixtures" / "s00"))
    panel = CampaignPanel(controller)
    panel.set_project(Campaign(campaign_id="field", label="새 측정"))
    assert panel.pages.count() == 3
    assert controller.campaign_project.campaign_id == "field"
    panel.show_comparison(
        {"rows": [], "errors": [{"run_id": "bad", "error": "stale"}], "notice": "Not an IBD rate"}
    )
    assert "bad" in panel.comparison_info.toPlainText()
    panel.close()


def test_standalone_campaign_needs_no_day4_or_fixture(app):
    from ibd_analysis.gui.campaign import CampaignSession, CampaignWindow

    session = CampaignSession(Campaign(campaign_id="standalone", label="No result needed"))
    window = CampaignWindow(session)
    window.show()
    app.processEvents()
    assert window.panel.project.campaign_id == "standalone"
    assert not hasattr(session, "spec")
    window.close()
    assert not session.timer.isActive()


def test_source_tool_restores_completed_result_state(app):
    from ibd_analysis.gui.campaign import CampaignSession
    from ibd_analysis.gui.viewmodels import JobView

    session = CampaignSession(Campaign(campaign_id="field", label="Field"))
    previous = JobView(state="complete", message="Existing result remains available")
    session.job = previous
    session.submit = lambda function, callback, *args, **kwargs: callback({"ok": True})
    panel = CampaignPanel(session)
    received = []
    panel.work(dict, received.append)
    assert received == [{"ok": True}]
    assert session.job == previous
    session.close()
    panel.close()


def test_new_gui_run_updates_code_but_resume_keeps_snapshot(app, spec, tmp_path, monkeypatch):
    from ibd_analysis.gui.runtime import ConnectedController
    from ibd_analysis.jobs.spec import code_snapshot

    old = spec.validated_replace(code={"old/version.py": "a" * 64})
    captured = []

    class Handle:
        def __init__(self, candidate, output, resume=False):
            captured.append((candidate, resume))

        def close(self, **kwargs):
            pass

        def poll(self):
            return []

    monkeypatch.setattr("ibd_analysis.gui.runtime.JobHandle", Handle)
    for resume in (False, True):
        controller = ConnectedController(old, tmp_path / str(resume))
        try:
            controller.start(resume=resume)
            assert captured[-1][0].code == (old.code if resume else code_snapshot())
            assert captured[-1][1] == resume
        finally:
            controller.close()
