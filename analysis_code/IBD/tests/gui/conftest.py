import os
from pathlib import Path

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"

from PySide6.QtWidgets import QApplication

from ibd_analysis.gui.fixture import FixtureController, load_fixture
from ibd_analysis.gui.window import MainWindow


@pytest.fixture(scope="session")
def app():
    application = QApplication.instance() or QApplication([])
    application.setStyle("Fusion")
    yield application


@pytest.fixture(scope="session")
def snapshot():
    return load_fixture(Path(__file__).parents[1] / "fixtures" / "s00")


@pytest.fixture
def window(app, snapshot):
    widget = MainWindow(FixtureController(snapshot))
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()
