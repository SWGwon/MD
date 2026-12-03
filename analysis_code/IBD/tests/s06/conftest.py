"""Small, explicitly synthetic ROOT inputs using S01's fixture writer."""

import json

import numpy as np
import pytest

from ibd_analysis.background import BackgroundConfig
from ibd_analysis.contracts import AnalysisConfig, EnergyWindow, MultiplicityConfig, VetoConfig
from ibd_analysis.io.manifest import build_manifest
from ibd_analysis.io.root_metadata import EXPECTED_METADATA
from ibd_analysis.jobs.spec import RunSpec
from tests.s01.conftest import root_factory  # noqa: F401


@pytest.fixture
def spec(tmp_path, root_factory):  # noqa: F811
    paths = []
    for part in (1, 2):
        times = np.array(
            [
                0,
                10_000_000,
                10_040_000,
                20_000_000,
                20_040_000,
                30_000_000,
                30_040_000,
                40_000_000,
                40_040_000,
                50_000_000,
                50_040_000,
                1_000_000_000,
            ],
            dtype=np.int64,
        )
        n = len(times)
        values = {}
        for ch in range(4):
            values[f"Charge_CH{ch}"] = np.full(n, 5971.0 if ch < 2 else 0.0)
            values[f"ShortCharge_CH{ch}"] = values[f"Charge_CH{ch}"].copy()
            values[f"PulseHeight_CH{ch}"] = np.full(n, 200.0 if ch < 2 else 0.0)
            values[f"Baseline_CH{ch}"] = np.full(n, 1000.0)
            values[f"PulseStart_T0_CH{ch}"] = np.full(n, 1000.0 if ch < 2 else 0.0)
        values["PulseHeight_CH2"][3] = 60
        values["PulseHeight_CH3"][5] = 70
        values["ChannelMask"] = np.full(n, 15, dtype=np.uint16)
        values["ChannelMask"][7] = 3
        path, _ = root_factory(
            part,
            ttt=1000 + times // 8,
            overrides=values,
            hardware={
                "trigger_polarity": "falling",
                "adc_bits": 14,
                "input_range_mvpp": 2000,
                "dsp_baseline_samples": 411,
            },
        )
        paths.append(path)
    manifest = build_manifest(paths, dataset_label="S06 synthetic pipeline fixture")
    sources = []
    for source in manifest.files:
        meta = json.loads(json.dumps(source.metadata))
        # Explicit fixture normalization of identical hardware declarations, not a
        # production fallback for PSC-03. S02 still rejects hardware-only manifests.
        for name, (key, expected) in EXPECTED_METADATA.items():
            target = meta["strings"] if isinstance(expected, str) else meta["parameters"]
            target[name] = meta["run_metadata"]["hardware"][key]
        meta["parameters"]["DspBaselineSamples"] = 411
        sources.append(source.validated_replace(metadata=meta))
    manifest = manifest.validated_replace(kind="synthetic", files=tuple(sources))
    config = AnalysisConfig(
        profile_name="S06 synthetic",
        prompt=EnergyWindow(low=2000, high=60000),
        delayed=EnergyWindow(low=10000, high=100000),
        veto=VetoConfig(
            ch2_threshold_adc=30,
            ch3_threshold_adc=30,
            threshold_basis="synthetic test only",
            pre_ns=20000,
            post_ns=200000,
        ),
        multiplicity=MultiplicityConfig(
            main_like_window=EnergyWindow(low=2000, high=100000),
            before_prompt_ns=200000,
            after_delayed_ns=200000,
        ),
    )
    return RunSpec(
        manifest=manifest,
        config=config,
        parts=(1, 2),
        cache_directory=str(tmp_path / "cache"),
        scalar_cache=str(tmp_path / "scalar"),
        background=BackgroundConfig(block_ns=200_000_000, bootstrap_replicates=100),
        chunk_entries=3,
    )
