"""Imports plus a small real Qt/PyQtGraph offscreen render; no GUI application claim."""

import importlib
import importlib.metadata
import json
import os
import platform
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYQTGRAPH_QT_LIB", "PySide6")
os.environ.setdefault("MPLBACKEND", "Agg")


def main() -> None:
    packages = {
        "pydantic": "pydantic",
        "numpy": "numpy",
        "scipy": "scipy",
        "uproot": "uproot",
        "awkward": "awkward",
        "pyarrow": "pyarrow",
        "PySide6": "PySide6",
        "pyqtgraph": "pyqtgraph",
        "matplotlib": "matplotlib",
        "ibd_analysis": "ibd-analysis",
    }
    for name in packages:
        importlib.import_module(name)
    import pyqtgraph as pg
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    widget = pg.PlotWidget(title="S00 synthetic import smoke")
    widget.plot([0, 1, 2], [0, 1, 0])
    widget.resize(400, 240)
    widget.show()
    app.processEvents()
    pixmap = widget.grab()
    if pixmap.isNull() or (pixmap.width(), pixmap.height()) != (400, 240):
        raise RuntimeError("offscreen Qt/PyQtGraph render failed")
    widget.close()
    app.quit()
    print(
        json.dumps(
            {
                "python": sys.version,
                "executable": sys.executable,
                "platform": platform.platform(),
                "qt_platform": "offscreen",
                "render_pixels": [400, 240],
                "packages": {d: importlib.metadata.version(d) for d in packages.values()},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
