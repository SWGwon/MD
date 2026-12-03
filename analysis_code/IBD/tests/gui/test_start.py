"""New-data GUI avoids stale selections and hidden source-model inheritance."""

import pytest
from PySide6.QtCore import Qt

from ibd_analysis.gui import start
from ibd_analysis.gui.start import StartWindow


@pytest.fixture
def home(app, tmp_path):
    window = StartWindow(output_root=tmp_path / "results")
    window.show()
    app.processEvents()
    yield window
    window.close()
    window.deleteLater()
    app.processEvents()


def row(path, status="ready"):
    return dict(
        path=str(path),
        name=path.name,
        status=status,
        reason="test reason",
        entries=10,
        elapsed_s=1.0,
        metadata_origin="ROOT 내장",
        signature={},
    )


def test_blank_start_and_file_exclusion(home, tmp_path):
    assert home.rows == [] and not home.start_button.isEnabled()
    assert home.mode.currentData() == "generic"
    assert home.reference.isHidden()
    good, bad = row(tmp_path / "new.root"), row(tmp_path / "writing.root", "unavailable")
    home.scan_ready(dict(rows=[good, bad]))
    assert home.selected_rows() == [good]
    assert home.start_button.isEnabled()
    assert home.table.item(1, 0).flags() == Qt.ItemFlag.NoItemFlags
    home.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert home.selected_rows() == [] and not home.start_button.isEnabled()


def test_paths_deduplicate_and_invalidate_selection(home, tmp_path):
    path = tmp_path / "name with spaces.root"
    home.scan_ready(dict(rows=[row(path)]))
    home.paths.add_paths([path, path])
    assert home.paths.paths() == [str(path)]
    assert home.rows == [] and not home.start_button.isEnabled()
    assert home.debounce.isActive()
    home.debounce.stop()


class PendingTask:
    def __init__(self, *_args, **_kwargs):
        self.closed = False

    def poll(self):
        return []

    def close(self, **_kwargs):
        self.closed = True


def test_refresh_cancel_and_failure_never_restore_stale_selection(home, tmp_path, monkeypatch):
    monkeypatch.setattr(start, "ProcessTask", PendingTask)
    home.paths.add_paths([tmp_path])
    home.debounce.stop()
    home.scan_ready(dict(rows=[row(tmp_path / "before.root")]))
    home.scan()
    task = home.task
    assert home.rows == [] and not home.start_button.isEnabled()
    assert home.paths.isEnabled()  # Scan stays responsive to new input.
    home.cancel_task()
    assert task.closed and home.task is None and not home.start_button.isEnabled()
    home.scan()
    home.task.poll = lambda: [dict(terminal=True, state="failed", message="missing input")]
    home.poll()
    assert "missing input" in home.status.text()
    assert not home.start_button.isEnabled()


def test_explicit_profiles_and_invalid_cuts(home, tmp_path, monkeypatch):
    monkeypatch.setattr(start, "ProcessTask", PendingTask)
    home.paths.add_paths([tmp_path])
    home.debounce.stop()
    home.scan_ready(dict(rows=[row(tmp_path / "data.root")]))
    home.cuts["prompt_low"].setValue(60000)
    home.start_analysis()
    assert home.task is None and home.status.text()
    home.cuts["prompt_low"].setValue(2000)
    home.cuts["dt_max_us"].setValue(2000)
    assert home.request()["cuts"]["dt_max_ns"] == 2_000_000
    home.mode.setCurrentIndex(home.mode.findData("profile"))
    assert home.reference.isVisible() and not home.cut_box.isEnabled()
    home.start_analysis()
    assert home.task is None  # Missing profile cannot silently fall back.
    home.mode.setCurrentIndex(home.mode.findData("generic"))
    home.start_analysis()
    assert home.task_kind == "prepare" and not home.paths.isEnabled()
    assert not home.start_button.isEnabled()
    home.cancel_task()
    assert home.paths.isEnabled() and home.start_button.isEnabled()


@pytest.mark.parametrize("with_data", [False, True])
def test_entrypoint_opens_new_data_without_previous_results(app, tmp_path, monkeypatch, with_data):
    from PySide6.QtWidgets import QApplication

    from ibd_analysis.cli import main

    def inspect_event_loop(_app):
        windows = [w for w in app.topLevelWidgets() if isinstance(w, StartWindow) and w.isVisible()]
        assert len(windows) == 1
        window = windows[0]
        assert window.mode.currentData() == "generic" and window.desktops == []
        assert window.paths.paths() == ([str(tmp_path)] if with_data else [])
        window.close()
        return 0

    monkeypatch.setattr(QApplication, "exec", inspect_event_loop)
    arguments = ["gui", "--offscreen"] + (["--data", str(tmp_path)] if with_data else [])
    assert main(arguments) == 0


def test_new_data_entrypoint_rejects_ignored_run_options(app, tmp_path, capsys):
    from ibd_analysis.cli import main

    assert main(["gui", "--data", str(tmp_path), "--parts", "1"]) == 2
    assert "--parts" in capsys.readouterr().err
    assert main(["gui", "--data", str(tmp_path), "--result", str(tmp_path)]) == 2
    assert "do not combine" in capsys.readouterr().err
