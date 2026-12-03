"""Independent time pairing includes rejected events and accounts for unplottable pairs."""

import copy
import csv
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LogNorm
from matplotlib.figure import Figure

from ibd_analysis.io.manifest import build_manifest
from ibd_analysis.jobs.access import open_result
from ibd_analysis.jobs.pipeline import run_pipeline
from ibd_analysis.jobs.storage import read_json
from ibd_analysis.reporting.diagnostic_figures import draw_document, export_document, plot_document
from ibd_analysis.reporting.diagnostics import build_plot_catalog
from ibd_analysis.reporting.time_pair_diagnostics import time_pair_histogram


@pytest.fixture
def time_result(spec, root_factory, tmp_path):
    # Includes an edge pair, failed energy cuts, rail QA, veto/unknown,
    # three-event multiplicity, negative/large/nonfinite Q, and exact dt bounds.
    times = np.array(
        [
            0,
            40000,
            1000000,
            1040000,
            2000000,
            2040000,
            3000000,
            3040000,
            4000000,
            4040000,
            4080000,
            5000000,
            5040000,
            6000000,
            6040000,
            7000000,
            7040000,
            8000000,
            8005000,
            8200000,
            10000000,
        ],
        dtype=np.int64,
    )
    q = np.full(len(times), 12000.0)
    q[[0, 1, 11, 13, 15]] = [70000, 4000, -100, 200000, np.nan]
    values = {}
    for ch in range(4):
        values[f"Charge_CH{ch}"] = q / 2 if ch < 2 else np.zeros(len(times))
        values[f"ShortCharge_CH{ch}"] = values[f"Charge_CH{ch}"].copy()
        values[f"PulseHeight_CH{ch}"] = np.full(len(times), 200.0 if ch < 2 else 0.0)
        values[f"Baseline_CH{ch}"] = np.full(len(times), 1000.0)
        values[f"PulseStart_T0_CH{ch}"] = np.full(len(times), 1000.0 if ch < 2 else 0.0)
    values["PulseHeight_CH0"][2] = 1000  # main rail proxy, finite raw Qsum
    values["PulseHeight_CH2"][4] = 60
    values["ChannelMask"] = np.full(len(times), 15, dtype=np.uint16)
    values["ChannelMask"][6] = 3  # unknown veto, observed main charge
    path, _ = root_factory(
        3,
        ttt=1000 + times // 8,
        overrides=values,
        hardware={
            "trigger_polarity": "falling",
            "adc_bits": 14,
            "input_range_mvpp": 2000,
            "dsp_baseline_samples": 411,
        },
    )
    manifest = build_manifest([path], dataset_label="Time-only diagnostic synthetic fixture")
    source = manifest.files[0]
    metadata = copy.deepcopy(source.metadata)
    for name in ("parameters", "strings"):
        metadata[name].update(spec.manifest.files[0].metadata[name])
    manifest = manifest.validated_replace(
        kind="synthetic", files=(source.validated_replace(metadata=metadata),)
    )
    spec = spec.validated_replace(manifest=manifest, parts=(3,))
    root = tmp_path / "time_result"
    assert run_pipeline(spec, root)["state"] == "complete"
    return root, open_result(root), times, q


def test_no_cuts_matches_independent_time_pairs_and_rebins(time_result, tmp_path):
    root, value, times, q = time_result
    pairs = [
        (i, j)
        for i in range(len(times))
        for j in range(i + 1, len(times))
        if 5000 <= int(times[j]) - int(times[i]) < 200000
    ]
    assert (17, 18) in pairs and (17, 19) not in pairs  # half-open dt window
    catalog = build_plot_catalog(root, value)
    raw = catalog["time_only_adc"]
    assert raw["available"] and not raw["issues"]
    totals = raw["totals"]
    assert totals["generated"] == len(pairs) > catalog["accepted_count"]
    expected = np.zeros((80, 80), dtype=np.int64)
    missing = outside = 0
    for p, d in pairs:
        x, y = q[p], q[d]
        if not np.isfinite([x, y]).all():
            missing += 1
        elif not (0 <= x <= 100000 and 0 <= y <= 100000):
            outside += 1
        else:
            expected[min(int(x / 1250), 79), min(int(y / 1250), 79)] += 1
    assert totals == dict(
        generated=len(pairs), plotted=int(expected.sum()), missing=missing, outside=outside
    )
    assert missing == 1 and outside == 2
    assert expected[56, 3] == 1  # prompt > 60000, delayed < 10000 survives
    np.testing.assert_array_equal(raw["counts"], expected)
    for bins in (20, 40, 80):
        doc = plot_document(catalog, "pd_time_only", bins)
        panel = doc["panels"][0]
        assert panel["x_edges"] == panel["y_edges"]
        assert (panel["x_edges"][0], panel["x_edges"][-1]) == (0, 100000)
        assert np.asarray(panel["counts"]).shape == (bins, bins)
        assert np.asarray(panel["counts"]).sum() == totals["plotted"]
        assert doc["population_counts"] == totals
        assert doc["time_window_ns"] == [5000, 200000]
        fig = Figure()
        FigureCanvasAgg(fig)
        draw_document(fig, doc)
        assert isinstance(fig.axes[0].collections[0].norm, LogNorm)
        assert "Time-window" in fig.axes[1].get_ylabel()
    output = Path(export_document(doc, tmp_path / "plot"))
    saved = json.loads((output / "data.json").read_text())
    assert saved["display"]["log_counts"] is True
    assert saved["population_counts"] == totals
    with (output / "data.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    assert {r["series"] for r in rows} == {"time_window_pairs"}
    assert sum(int(r["value"]) for r in rows) == totals["plotted"]
    # The original accepted result is unchanged by displaying the before-cut sample.
    assert open_result(root)["result"]["candidate_count"] == catalog["accepted_count"]


def test_time_pairs_require_sealed_diagnostics_and_original_integer_time(time_result):
    root, value, _, _ = time_result
    segment = value["manifest"]["segments"][0]
    binding_path = next(root.glob("segments/*/binding.json"))
    directory = binding_path.parent.relative_to(root)
    binding = read_json(binding_path)
    table = pq.read_table(Path(binding["feature_cache"]) / "records.parquet")
    records = {k: table[k].to_numpy().copy() for k in table.column_names}
    index = read_json(root / "index.json")
    edges = np.linspace(0, 100000, 81)
    # Deliberately unusable calibrated values must not affect the raw ADC plot.
    records["energy_value"][:] = np.nan
    records["energy_status"][:] = 1
    original = time_pair_histogram(
        root, directory, records, segment, value["result"]["config"], index, edges
    )
    assert original[1]["plotted"] > 0
    records["local_ns"][1] += 8
    with pytest.raises(ValueError, match="feature times"):
        time_pair_histogram(
            root, directory, records, segment, value["result"]["config"], index, edges
        )
    index["files"].pop(str(directory / "selection/diagnostic_pairs.parquet"))
    with pytest.raises(ValueError, match="not sealed"):
        time_pair_histogram(
            root, directory, records, segment, value["result"]["config"], index, edges
        )


def test_missing_time_pair_artifact_disables_only_time_pair_plot(time_result):
    root, value, _, _ = time_result
    path = next(root.glob("segments/*/selection/diagnostic_pairs.parquet"))
    path.unlink()
    catalog = build_plot_catalog(root, value)
    assert not catalog["time_only_adc"]["available"]
    assert catalog["time_only_adc"]["counts"] == []
    assert catalog["time_only_adc"]["totals"] == {}
    doc = plot_document(catalog, "pd_time_only")
    assert not doc["available"] and doc["lookup_issues"]
    assert plot_document(catalog, "pd")["available"]
    assert catalog["control_spectra"]["available"]
