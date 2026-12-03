"""Write explicit S06 reproduction inputs, preserving S03/S04 exploratory settings."""

import argparse
from pathlib import Path

import numpy as np

from ibd_analysis.background import BackgroundConfig
from ibd_analysis.contracts import AnalysisConfig, ArtifactRef, DatasetManifest, SourceEventRef
from ibd_analysis.io.cache import atomic_json, sha256_file
from ibd_analysis.jobs.access import WaveformBinding, WaveformLinks
from ibd_analysis.jobs.spec import RunSpec


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[2]
    manifest = DatasetManifest.read_json(root / "docs/handoff/S01_artifacts/manifest.json")
    config = AnalysisConfig.read_json(
        "/home/sgwon/MD/results/ibd/gui/S03/parts01_02_chunk100000/config.json"
    )
    atomic_json(args.output / "config.json", config.model_dump(mode="json"))
    atomic_json(args.output / "background_config.json", BackgroundConfig().model_dump(mode="json"))
    bindings = []
    for part in (1, 30, 58):
        source = next(f for f in manifest.files if f.part == part)
        path = Path(
            f"/home/sgwon/MD/data/field_test/analysis_20260909/audit/day4_part{part:02d}_raw_validation.npz"
        )
        with np.load(path, allow_pickle=False) as archive:
            entries = archive["entry"]
            rows = len(entries)
            entry = int(entries[0])
        bindings.append(
            WaveformBinding(
                source=SourceEventRef.create(
                    source.input_fingerprint.sha256, source.tree_cycle, entry
                ),
                artifact=ArtifactRef(
                    path=str(path), sha256=sha256_file(path), format="npz", rows=rows
                ),
                row=0,
            )
        )
    links = WaveformLinks(caches=tuple(bindings))
    path = args.output / "waveforms.json"
    atomic_json(path, links.model_dump(mode="json"))
    spec = RunSpec(
        manifest=manifest,
        config=config,
        parts=(1,),
        scalar_cache=str(root / "cache/S01/day4_scalar"),
        cache_directory=str(root / "cache/S06/day4"),
        reuse_s04="/home/sgwon/MD/results/ibd/gui/S04/day4_all",
        waveform_links=ArtifactRef(
            path=str(path.resolve()), sha256=sha256_file(path), format="json"
        ),
    )
    for name, value in (
        ("part01", spec),
        ("all58", spec.validated_replace(parts=tuple(range(1, 59)))),
        ("preview01", spec.validated_replace(mode="preview")),
    ):
        atomic_json(args.output / f"job_{name}.json", value.model_dump(mode="json"))
    print(args.output)


if __name__ == "__main__":
    main()
