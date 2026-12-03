import json

import numpy as np
import pyarrow.parquet as pq
import pytest

from ibd_analysis.background import BackgroundConfig, analyze_segment, summarize
from ibd_analysis.background.artifacts import control_source_refs, write_segment
from ibd_analysis.contracts import TimeInterval
from tests.s04.support import setup


def test_nonstationary_rates_require_weighted_normalization():
    rng = np.random.default_rng(904)
    # First half has high rate and broad GTI; second half has narrow GTIs and low rate.
    gti = [(0, 2_000_000_000), (3_000_000_000, 3_100_000_000), (3_200_000_000, 3_300_000_000)]
    times = [0, 4_000_000_000]
    q = [0.0, 0.0]
    for i, (lo, hi) in enumerate(gti):
        for value in (1500.0, 3500.0):
            count = rng.poisson((hi - lo) / 1e9 * (500 if i == 0 else 100))
            times.extend((rng.uniform(lo, hi, count) // 8 * 8).astype(np.int64))
            q.extend([value] * count)
    order = np.argsort(times)
    a, s, c = setup(
        np.asarray(times)[order],
        np.asarray(q)[order],
        dt_min_ns=5000,
        dt_max_ns=200000,
        good=tuple(
            TimeInterval(start_ns=lo, stop_ns=hi, reason="known rate regime") for lo, hi in gti
        ),
    )
    bg = BackgroundConfig(
        shifts_ns=(10_000_000, 20_000_000), block_ns=1_000_000_000, bootstrap_replicates=100
    )
    r = analyze_segment(a, s, c, bg)
    result = summarize([r], c, bg, provenance={"synthetic": "inhomogeneous"})
    # Independent normalization from persisted ingredients, no production summary call.
    top = bottom = 0.0
    for block in r.blocks:
        weight = (
            block["prompt_singles"] * block["delayed_singles"] - block["overlapping_role_singles"]
        ) / block["clean_time_s"] ** 2
        top += weight * block["opportunity_s2"][0]
        bottom += weight * sum(block["opportunity_s2"][1:])
    assert result["backgrounds"][0]["alpha"] == pytest.approx(top / bottom)
    assert abs(result["backgrounds"][0]["alpha"] - result["geometric_alpha"]) > 0.003
    # Event reuse never links one of the different GTIs, even after displacement.
    for name in ("shift_10000000", "shift_20000000"):
        tab = r.tables[name]
        for p, d, moved in zip(
            tab["prompt_source_ns"][tab["accepted"]],
            tab["delayed_source_ns"][tab["accepted"]],
            tab["late_view_ns"][tab["accepted"]],
            strict=True,
        ):
            assert any(lo <= min(p, d, moved) and max(p, d, moved) < hi for lo, hi in gti)


def test_saved_control_roundtrip_and_source_identity(tmp_path):
    a, s, c = setup([0, 160, 200, 600, 1000, 16000, 32000], [0, 1500, 3500, 3500, 3500, 0, 0])
    bg = BackgroundConfig(shifts_ns=(400, 800), block_ns=16000, bootstrap_replicates=100)
    r = analyze_segment(a, s, c, bg)
    path = tmp_path / "output"
    artifacts = write_segment(
        path,
        r,
        provenance={"config": c.model_dump(mode="json")},
        input_evidence={"kind": "synthetic"},
    )
    stored = pq.read_table(artifacts["shift_400"]["path"]).to_pylist()
    row = next(row for row in stored if row["accepted"])
    refs = control_source_refs(s, row, namespace="shift_400")
    refs2 = control_source_refs(s, row, namespace="shift_800")
    assert refs["prompt"] == refs2["prompt"]
    assert refs["source_pair_id"] == refs2["source_pair_id"]
    assert refs["namespace"] != refs2["namespace"]
    assert json.loads((path / "segment.json").read_text())["complete"]
    with pytest.raises(FileExistsError):
        write_segment(path, r, provenance={}, input_evidence={})


@pytest.mark.parametrize(
    "changes",
    [
        {"shifts_ns": (True,)},
        {"shifts_ns": (1.5,)},
        {"shifts_ns": (0,)},
        {"shifts_ns": (1000, 1000)},
        {"block_ns": 1},
        {"bootstrap_replicates": 0},
    ],
)
def test_invalid_background_config(changes):
    with pytest.raises(ValueError):
        BackgroundConfig(**changes)


def test_unknown_context_and_negative_shift():
    unknown = (TimeInterval(start_ns=560, stop_ns=624, reason="stream corruption"),)
    a, s, c = setup(
        [0, 160, 200, 560, 600, 1000, 1040, 16000, 32000],
        [0, 1500, 3500, 0, 3500, 1500, 3500, 0, 0],
        unknown=unknown,
        good=(
            TimeInterval(start_ns=0, stop_ns=560, reason="valid before"),
            TimeInterval(start_ns=624, stop_ns=32000, reason="valid after"),
        ),
    )
    bg = BackgroundConfig(shifts_ns=(-400, 400), block_ns=16000, bootstrap_replicates=100)
    r = analyze_segment(a, s, c, bg)
    assert r.exposure.analysis_exposure_s == pytest.approx((32000 - 64) / 1e9)
    for tab in r.tables.values():
        assert not np.any(tab["accepted"] & (tab["context"] != 0))
    # Moving delayed 600 forward to 1000 would cross explicit stream damage, excluded.
    tab = r.tables["shift_-400"]
    assert not np.any(tab["accepted"] & (tab["delayed_entry"] == 4))
