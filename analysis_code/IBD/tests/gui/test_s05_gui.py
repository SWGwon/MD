import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QItemSelectionModel, QPointF, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QAbstractItemView, QLabel, QTableView

from ibd_analysis.contracts import (
    AnalysisConfig,
    ArtifactRef,
    BackgroundSummary,
    CalibrationRef,
    Capability,
    CutflowRow,
    WaveformLookup,
    content_hash,
)
from ibd_analysis.gui.controller import GuiController
from ibd_analysis.gui.fixture import FixtureController, FixtureRows
from ibd_analysis.gui.models import CandidateTableModel
from ibd_analysis.gui.viewmodels import CandidateQuery, EventDetail, JobView
from ibd_analysis.gui.widgets import ChartPanel, EventPanel
from ibd_analysis.gui.window import MainWindow

from .support import SyntheticRows


def test_all_tabs_offscreen_and_provenance(window, app, tmp_path):
    assert window.tabs.count() == 9
    assert "실제 측정 결과 아님" in window.provenance.text()
    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        app.processEvents()
        rendered = window.grab()
        assert not rendered.isNull()
        assert rendered.width() >= 1000 and rendered.height() >= 700
        assert rendered.save(str(tmp_path / f"tab{index}.png"))
    assert window.snapshot.result.status == "preview"
    assert not window.preview_button.isEnabled()
    assert not window.full_button.isEnabled()
    assert not window.cancel_button.isEnabled()
    assert not window.resume_button.isEnabled()
    assert "DAQ live time: unknown" in window.exposure_text.text()
    assert window.cutflow_table.rowCount() == 0
    assert window.background_table.item(0, 1).text().startswith("unavailable")
    assert window.scope_table.item(0, 6).text().startswith("0 ≤ t < 8000000 ns")


def test_profile_form_roundtrip_and_result_remains_bound(window, tmp_path):
    result_json = window.snapshot.result.to_json()
    original_hash = window.snapshot.result.config_hash
    window.editor.fields["dt_max"].setText("500.008")
    window.editor.fields["ch2"].setText("42")
    window.editor.name.setText("복제 profile")
    assert window.controller.draft_error is None
    assert window.controller.draft.dt_max_ns == 500_008
    assert window.controller.draft.veto.ch2_threshold_adc == 42
    assert window.controller.draft.veto.ch3_threshold_adc == 30
    assert window.controller.draft.veto.logic == "OR"
    assert window.controller.draft.veto.inband_half_width_ns is None
    assert window.controller.dirty
    assert "표시 결과는 이전 설정" in window.config_state.text()
    assert window.model.config_hash == original_hash
    assert window.snapshot.result.to_json() == result_json
    profile = tmp_path / "profile.json"
    window.controller.save_profile(profile)
    saved = AnalysisConfig.read_json(profile)
    assert saved.fingerprint() == window.controller.draft.fingerprint()
    window.editor.restore(window.snapshot.result.config)
    assert not window.controller.dirty
    window.controller.load_profile(profile)
    window.editor.populate()
    assert window.editor.fields["dt_max"].text() == "500.008"
    assert window.editor.fields["ch2"].text() == "42.0"
    assert window.controller.draft.to_json() == saved.to_json()
    assert not list(tmp_path.glob(".profile.json.*"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("dt_min", "200"),
        ("dt_max", "nan"),
        ("dt_min", "0.0001"),
        ("prompt_high", "1"),
        ("ch2", "0"),
        ("ch3", "-1"),
        ("main0", "123"),
    ],
)
def test_invalid_edits_disable_save_and_requests(window, tmp_path, field, value):
    window.controller.connected = True
    window.editor.fields[field].setText(value)
    assert window.controller.draft_error
    assert not window.save_button.isEnabled()
    assert not window.preview_button.isEnabled()
    assert not window.controller.request_action("full")
    with pytest.raises(ValueError):
        window.controller.save_profile(tmp_path / "invalid.json")
    assert not (tmp_path / "invalid.json").exists()


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d["veto"].update(logic="AND"),
        lambda d: d.update(psd_enabled=True),
        lambda d: d["veto"].update(inband_half_width_ns=100),
        lambda d: d.update(
            prompt=dict(d["prompt"], unit="calibrated_MeV"),
            delayed=dict(d["delayed"], unit="calibrated_MeV"),
        ),
    ],
)
def test_json_rejects_unsupported_physics_controls(window, mutation):
    data = window.controller.draft.model_dump(mode="json")
    mutation(data)
    window.editor.json_editor.setPlainText(json.dumps(data))
    assert window.controller.draft_error
    QTest.mouseClick(window.editor.apply_json, Qt.MouseButton.LeftButton)
    assert window.controller.draft_error
    assert window.controller.draft.veto.logic == "OR"
    assert not window.controller.draft.psd_enabled
    assert not window.editor.psd.isEnabled()
    assert not window.editor.unit.model().item(3).isEnabled()


def test_rejected_file_load_is_transactional(window, tmp_path):
    before = window.controller.draft.fingerprint()
    profile = tmp_path / "broken.json"
    profile.write_text('{"profile_name": "x", "profile_name": "y"}')
    with pytest.raises(ValueError, match="duplicate"):
        window.controller.load_profile(profile)
    assert window.controller.draft.fingerprint() == before
    assert window.controller.draft_error is None


def test_calibration_units_and_direct_adc_mev_path(snapshot, app, tmp_path):
    caps = snapshot.manifest.capabilities.validated_replace(
        mev_calibration=Capability(status="available", reason="S05 test-only validated reference")
    )
    manifest = snapshot.manifest.validated_replace(capabilities=caps)
    result = snapshot.result.validated_replace(manifest_hash=manifest.fingerprint())
    calibrated = replace(snapshot, manifest=manifest, result=result)
    window = MainWindow(FixtureController(calibrated))
    try:
        config = result.config
        references = tuple(
            CalibrationRef(
                calibration_id=unit,
                artifact_path=f"synthetic-{unit}.json",
                artifact_sha256="a" * 64,
                output_unit=unit,
                status="nominal_assumption" if unit == "nominal_NPE" else "validated",
                valid_segment_ids=tuple(s.segment_id for s in manifest.segments),
                evidence="S05 UI reference fixture only; no measured calibration",
            )
            for unit in ("nominal_NPE", "calibrated_NPE", "calibrated_MeV")
        )
        for unit in ("nominal_NPE", "calibrated_NPE", "calibrated_MeV"):
            changed = config.validated_replace(
                calibrations=references,
                prompt=config.prompt.validated_replace(unit=unit),
                delayed=config.delayed.validated_replace(unit=unit),
                multiplicity=config.multiplicity.validated_replace(
                    main_like_window=config.multiplicity.main_like_window.validated_replace(
                        unit=unit
                    )
                ),
            )
            path = tmp_path / f"{unit}.json"
            path.write_text(changed.to_json())
            window.controller.load_profile(path)
            window.editor.populate()
            assert window.editor.unit.currentText() == unit
            assert all(window.editor.unit.model().item(i).isEnabled() for i in range(4))
            assert unit in window.config_state.text()
            assert "ADC_sample" in window.model.data(window.model.index(0, 5))
        # Removing nominal/NPE references still permits the explicitly direct ADC → MeV path.
        direct = changed.validated_replace(calibrations=(references[2],))
        window.editor.restore(direct)
        assert window.controller.draft.prompt.unit == "calibrated_MeV"
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_stable_selection_sort_filter_and_copy(window):
    pair = window.snapshot.result.candidates[2]
    assert window.select_pair_id(pair.pair_id)
    window._sort(4)
    assert window.controller.selected_pair.pair_id == pair.pair_id
    assert window.model.pair_at(window.table.currentIndex().row()).pair_id == pair.pair_id
    window._sort(4)
    assert window.controller.selected_pair.pair_id == pair.pair_id
    QTest.mouseClick(window.copy_id, Qt.MouseButton.LeftButton)
    assert window.controller.selected_pair.pair_id == pair.pair_id
    window.filter_state.setCurrentText("rejected")
    QTest.mouseClick(window.filter_button, Qt.MouseButton.LeftButton)
    assert window.model.rowCount() == 2
    assert window.controller.selected_pair is None
    assert window.prompt_panel.current_detail is None
    window.filter_text.setText("no such source")
    window._filter()
    assert window.model.rowCount() == 0
    window._clear_filter()
    assert window.model.rowCount() == 3
    assert window.select_pair_id(pair.pair_id)
    assert window.prompt_panel.current_detail.event.source == pair.prompt


def test_missing_waveform_and_cut_reasons(window):
    pair = window.snapshot.result.candidates[0]
    window.select_pair_id(pair.pair_id)
    assert "MULTIPLICITY: 제외" in window.cut_details.text()
    assert "SHARED_EVENT: 제외" in window.cut_details.text()
    for panel, source in ((window.prompt_panel, pair.prompt), (window.delayed_panel, pair.delayed)):
        assert panel.current_detail.event.source == source
        assert source.source_id in panel.source.text()
        assert f"entry {source.entry_index}" in panel.source.text()
        assert "PSD 없음" in panel.summary.text()
        assert "ADC_sample" in panel.summary.text()
        assert len(panel.channels) == 4
        for ch in panel.channels:
            assert "이 사건의 파형 미연결" in ch.waveform_status.text()
            assert ch.plot.isHidden()
            assert len(ch.plot.listDataItems()) == 0


def test_chart_point_click_selects_exact_pair(window, app):
    window.tabs.setCurrentIndex(3)
    app.processEvents()
    chart = next(c for c in window.findChildren(ChartPanel) if c.title().endswith("· Δt"))
    position = chart.plot.mapFromScene(chart.plot.plotItem.vb.mapViewToScene(QPointF(3, 80)))
    QTest.mouseClick(chart.plot.viewport(), Qt.MouseButton.LeftButton, pos=position)
    app.processEvents()
    assert window.controller.selected_pair.pair_id == window.snapshot.result.candidates[2].pair_id
    assert (
        window.prompt_panel.current_detail.event.source
        == window.snapshot.result.candidates[2].prompt
    )


def test_fixture_or_unknown_and_saturation_are_visible(window):
    expected = [
        (1, "signal", "no_signal", "true"),
        (2, "no_signal", "signal", "true"),
        (3, "unobserved", "no_signal", "unknown"),
        (4, "signal", "no_signal", "true"),
    ]
    for entry, ch2, ch3, truth in expected:
        window.dq_table.selectRow(entry)
        detail = window.dq_inspector.current_detail
        assert detail.event.source.entry_index == entry
        assert window.dq_table.item(entry, 2).text() == ch2
        assert window.dq_table.item(entry, 3).text() == ch3
        assert window.dq_table.item(entry, 4).text() == truth
        assert f"ch2 OR ch3 = {truth}" in window.dq_inspector.summary.text()
    assert "ADC_RAIL_PROXY" in window.dq_inspector.summary.text()
    assert window.dq_inspector.current_detail.event.feature_status == "invalid"
    window.dq_table.selectRow(3)
    assert "채널 미관측" in window.dq_inspector.channels[2].waveform_status.text()
    window.dq_part.setCurrentIndex(2)
    assert window.dq_table.isRowHidden(3)
    assert not window.dq_table.isRowHidden(12)
    assert window.dq_inspector.current_detail is None


def test_late_responses_and_mismatched_detail_rejected(snapshot):
    controller = GuiController(snapshot, query_enabled=True)
    pair0, _, pair2 = snapshot.result.candidates
    controller.select_pair(pair0)
    old_token = controller.detail_token
    controller.select_pair(pair2)
    current_token = controller.detail_token
    details = {d.event.source.source_id: d for d in snapshot.diagnostics}
    first = details[pair0.prompt.source_id], details[pair0.delayed.source_id]
    last = details[pair2.prompt.source_id], details[pair2.delayed.source_id]
    assert not controller.deliver_details(old_token, *first)
    with pytest.raises(ValueError, match="differ"):
        controller.deliver_details(current_token, *first)
    assert controller.deliver_details(current_token, *last)
    controller.request_query(CandidateQuery(state="rejected"))
    old_query = controller.query_token
    controller.request_query(CandidateQuery(state="accepted"))
    assert not controller.deliver_rows(old_query, FixtureRows(()))
    assert controller.rows.row_count() == 3


def test_job_states_are_messages_not_fake_process_execution(window):
    controller = window.controller
    emitted = QSignalSpy(controller.action_requested)
    assert not controller.request_action("full")
    assert emitted.count() == 0
    controller.connected = True
    controller.set_job(
        JobView(
            state="running",
            stage="test stage",
            completed=3,
            total=10,
            config_hash=controller.draft.fingerprint(),
        )
    )
    assert window.cancel_button.isEnabled()
    assert not window.full_button.isEnabled()
    assert window.progress.value() == 300
    assert controller.request_action("cancel")
    assert emitted.count() == 1
    controller.set_job(
        JobView(
            state="cancelled",
            stage="test stage",
            completed=3,
            total=10,
            config_hash=controller.draft.fingerprint(),
            checkpoint_path="test-only",
        )
    )
    assert "cancelled" in window.job_state.text()
    assert window.resume_button.isEnabled()
    window.editor.fields["ch3"].setText("50")
    assert not window.resume_button.isEnabled()
    assert not controller.request_action("resume")
    assert window.snapshot.result.status == "preview"


def test_waveform_provenance_and_unobserved_channel_mask(snapshot, app):
    detail = snapshot.diagnostics[3]  # missing ch2: zero-filled samples must remain hidden
    artifact = ArtifactRef(path="s05-test-array", sha256="b" * 64, format="npz", rows=1)
    lookup = WaveformLookup(
        source=detail.event.source,
        lookup_id="lookup:v1:"
        + content_hash(
            [
                "waveform-lookup",
                1,
                detail.event.source.source_id,
                "validated_waveform_cache",
                artifact.sha256,
                0,
            ]
        ),
        status="available",
        kind="validated_waveform_cache",
        artifact=artifact,
        record_index=0,
        reason="synthetic UI plot test",
        verification_evidence=("S05 test array mapping",),
    )
    samples = np.full((4, detail.event.record_length_samples), 1000, dtype=np.uint16)
    supplied = replace(detail, lookup=lookup, waveform=samples)
    panel = EventPanel("S05 waveform display test", snapshot.manifest, snapshot.result.config)
    try:
        panel.set_detail(supplied)
        assert panel.channels[2].plot.isHidden()
        assert not panel.channels[0].plot.isHidden()
        assert len(panel.channels[0].plot.listDataItems()) == 1
        assert not supplied.waveform.flags.writeable
        samples[:] = 0
        assert supplied.waveform[0, 0] == 1000
        with pytest.raises(ValueError, match="unverified/missing"):
            replace(detail, waveform=samples)
        with pytest.raises(ValueError, match="mapping mismatch"):
            EventDetail(snapshot.diagnostics[0].event, detail.tag, lookup)
    finally:
        panel.deleteLater()
        app.processEvents()


def test_negative_background_and_supplied_cutflow_stay_signed(snapshot, app):
    background = BackgroundSummary(
        control="off_time",
        status="unvalidated",
        on_count=1,
        off_count=8,
        alpha=0.5,
        alpha_definition="synthetic UI input only",
        excess=-3,
        variance=None,
        uncertainty_method="not supplied",
        shared_event_covariance=None,
    )
    result = snapshot.result.validated_replace(
        backgrounds=(background,),
        cutflow=(
            CutflowRow(
                stage="S05 display test",
                population="pairs",
                entered=3,
                passed=1,
                rejected=1,
                unknown=1,
            ),
        ),
    )
    window = MainWindow(FixtureController(replace(snapshot, result=result)))
    try:
        assert window.background_table.item(0, 5).text() == "-3.0"
        assert window.background_table.item(0, 1).text() == "unvalidated"
        assert window.cutflow_table.item(0, 5).text() == "1"
        assert "확정 IBD 수" in " ".join(w.text() for w in window.findChildren(QLabel))
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_250k_virtual_rows_scroll_selection_and_large_integer_ids(snapshot, app):
    rows = SyntheticRows(snapshot.result.candidates[2])
    model = CandidateTableModel(rows, snapshot.result.config_hash, {})
    assert model.rowCount() == 250_003
    assert rows.hydrated == 0  # No rows fetched to construct or count the model.
    table = QTableView()
    table.setModel(model)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.resize(1200, 500)
    table.show()
    try:
        for row in (0, 127, 128, 100_001, 200_000, 250_002, 99_999):
            table.scrollTo(model.index(row, 0), QAbstractItemView.ScrollHint.PositionAtCenter)
            table.selectionModel().setCurrentIndex(
                model.index(row, 0),
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            app.processEvents()
            pair = model.data(model.index(row, 0), model.PairRole)
            assert pair.pair_id == rows.ids[row]
            assert rows.find_row(pair.pair_id) == row
            assert model.data(model.index(row, 2)) == str(2**53 + 101 + 2 * row)
            assert model.cached_row_count <= model.page_size * model.max_pages
        assert rows.hydrated < 2500
        assert max(limit for _, limit in rows.requests) <= 128
        # Reordering is supplied by a store; the ID itself is stable across view order changes.
        last_id = rows.ids[250_002]
        assert model.pair_at(rows.find_row(last_id)).pair_id == last_id
    finally:
        table.close()
        table.deleteLater()
        app.processEvents()


def test_stale_candidate_pages_are_not_shown(snapshot):
    rows = FixtureRows([snapshot.result.candidates[0].validated_replace(config_hash="c" * 64)])
    model = CandidateTableModel(rows, snapshot.result.config_hash, {})
    with pytest.raises(ValueError, match="stale config"):
        model.pair_at(0)


def test_fixture_loader_rejects_observed_data(snapshot, tmp_path):
    from ibd_analysis.gui.fixture import load_fixture

    manifest = snapshot.manifest.validated_replace(kind="observed")
    (tmp_path / "manifest.json").write_text(manifest.to_json())
    (tmp_path / "result.json").write_text(snapshot.result.to_json())
    with pytest.raises(ValueError, match="synthetic data only"):
        load_fixture(Path(tmp_path))
