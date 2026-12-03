"""Launch a new data selection, a saved job/result, or an explicit development fixture."""

import argparse
import os
from pathlib import Path


def launch_connected(args):
    if args.offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    from PySide6.QtWidgets import QApplication

    from ibd_analysis.campaign.models import Campaign
    from ibd_analysis.cli import spec_from_args
    from ibd_analysis.jobs.access import WaveformLinks
    from ibd_analysis.jobs.spec import RunSpec

    from .runtime import ConnectedController, Desktop

    data = getattr(args, "data", None)
    if data and any((args.result, args.job, args.manifest, args.config, args.campaign)):
        raise ValueError(
            "--data opens a new analysis; do not combine it with saved job/result/project inputs"
        )
    project_path = getattr(args, "campaign", None)
    project = Campaign.load(project_path) if project_path else None
    if project and not any((args.result, args.job, args.manifest, args.config)):
        from .campaign import CampaignSession, CampaignWindow

        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        session = CampaignSession(project, str(project_path.resolve()))
        window = CampaignWindow(session)
        window.show()
        app.aboutToQuit.connect(session.close)
        code = app.exec()
        session.close()
        return code
    if not project and not any((args.result, args.job, args.manifest, args.config)):
        unsupported = [
            key
            for key in (
                "features",
                "background",
                "gain_contexts",
                "parts",
                "preview",
                "scalar_cache",
                "cache",
                "reuse_s04",
                "waveforms",
                "chunk",
            )
            if getattr(args, key, None)
        ]
        if unsupported:
            raise ValueError(
                "새 데이터 화면에서는 GUI 설정을 사용하세요. "
                "이 옵션은 --manifest/--job 실행에 사용합니다: "
                + ", ".join("--" + key.replace("_", "-") for key in unsupported)
            )
        from .start import StartWindow

        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        app.setApplicationName("Truck detector analysis")
        window = StartWindow(
            inputs=data or (),
            output_root=args.output,
            metadata_directory=getattr(args, "metadata_directory", None),
        )
        window.show()
        code = app.exec()
        window.shutdown()
        return code
    if args.result:
        spec = RunSpec.read_json(args.result / "job.json")
    else:
        spec = spec_from_args(args)
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    links = (
        WaveformLinks.read_json(args.waveforms).model_dump(mode="json") if args.waveforms else None
    )
    controller = ConnectedController(
        spec,
        args.output or Path.cwd() / "results" / spec.identity(),
        links=links,
    )
    if project:
        controller.campaign_project = project
        controller.campaign_path = str(project_path.resolve())
    desktop = Desktop(controller)
    if args.result:
        controller.reopen(args.result)
    code = app.exec()
    controller.close()
    del desktop
    return code


def main(argv=None):
    import sys

    arguments = list(sys.argv[1:] if argv is None else argv)
    if "--fixture-dir" not in arguments:
        from ibd_analysis.cli import main as cli_main

        return cli_main(["gui", *arguments])
    parser = argparse.ArgumentParser(description="S05 synthetic fixture GUI (실제 측정 결과 아님)")
    parser.add_argument("--fixture-dir", type=Path, default=Path("tests/fixtures/s00"))
    parser.add_argument("--offscreen", action="store_true")
    parser.add_argument("--screenshot", type=Path, help="현재 화면 PNG 저장 후 종료")
    args = parser.parse_args(argv)
    if args.offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    from .fixture import FixtureController, load_fixture
    from .window import launch

    try:
        snapshot = load_fixture(args.fixture_dir)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return launch(FixtureController(snapshot), screenshot=args.screenshot)


if __name__ == "__main__":
    raise SystemExit(main())
