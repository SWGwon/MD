import json
import shutil
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from ibd_analysis.jobs.access import open_result
from ibd_analysis.jobs.pipeline import run_pipeline
from ibd_analysis.jobs.storage import read_json
from ibd_analysis.reporting.control_diagnostics import _energy_hist
from ibd_analysis.reporting.diagnostic_figures import draw_document, export_document, plot_document
from ibd_analysis.reporting.diagnostics import GUIDES, build_plot_catalog


@pytest.fixture
def completed(spec, tmp_path):
    spec = spec.validated_replace(
        config=spec.config.validated_replace(
            final_selection="all_pairs",
            multiplicity=spec.config.multiplicity.validated_replace(
                max_extra_events=100, shared_event_policy="allow"
            ),
        ),
        background=spec.background.validated_replace(
            shifts_ns=(30_000_000, 40_000_000),
            block_ns=1_000_000_000,
        ),
    )
    root = tmp_path / "result"
    assert run_pipeline(spec, root)["state"] == "complete"
    return root, open_result(root)


def test_spectra_match_independent_source_join_and_saved_totals(completed):
    root, value = completed
    catalog = build_plot_catalog(root, value)
    spectra = catalog["control_spectra"]
    assert spectra["available"] and not spectra["issues"]
    assert len(spectra["feature_evidence"]) == 2
    expected = {k: {r: [] for r in ("prompt", "delayed")} for k in spectra["counts"]}
    # Independent row-by-row lookup keyed by segment's original source entry.
    for binding_path in sorted(root.glob("segments/*/binding.json")):
        binding = read_json(binding_path)
        table = pq.read_table(Path(binding["feature_cache"]) / "records.parquet")
        lookup = {row["entry_index"]: row["energy_value"] for row in table.to_pylist()}
        for name in expected:
            rows = pq.read_table(binding_path.parent / "background/controls" / f"{name}.parquet")
            for row in rows.to_pylist():
                if row["accepted"]:
                    for role in ("prompt", "delayed"):
                        expected[name][role].append(lookup[row[f"{role}_entry"]])
    for name, roles in expected.items():
        for role, energies in roles.items():
            np.testing.assert_array_equal(
                spectra["counts"][name][role],
                np.histogram(energies, catalog["observable_edges"][role])[0],
            )
            assert sum(spectra["counts"][name][role]) == sum(catalog["controls"][name])
    assert sum(len(v["prompt"]) for k, v in expected.items() if k.startswith("shift_")) > 0
    for bins in (20, 40, 80):
        for key in ("accidental", "accidental_prompt", "accidental_delayed"):
            doc = plot_document(catalog, key, bins)
            assert doc["available"]
            assert sum(doc["panels"][1]["series"][0]["y"]) == pytest.approx(
                catalog["background_summary"]["excess"]
            )
        shape = plot_document(catalog, "shift_prompt_shape", bins)
        assert shape["available"]
        for series in shape["panels"][0]["series"]:
            assert sum(series["y"]) == pytest.approx(1)
        mult = plot_document(catalog, "multiplicity_dt", bins)
        before, accepted, rejected = [np.array(s["y"]) for s in mult["panels"][0]["series"]]
        np.testing.assert_array_equal(before, accepted + rejected)
        assert sum(accepted) == catalog["background_summary"]["on_count"]


@pytest.mark.parametrize("problem", ["missing", "checksum", "stale_key"])
def test_untrusted_single_segment_disables_all_energy_but_keeps_time_plots(completed, problem):
    root, value = completed
    original = build_plot_catalog(root, value)
    binding = read_json(next(root.glob("segments/*/binding.json")))
    cache = Path(binding["feature_cache"])
    if problem == "missing":
        shutil.rmtree(cache)
    elif problem == "checksum":
        with (cache / "records.parquet").open("ab") as handle:
            handle.write(b"changed")
    else:
        from ibd_analysis.jobs.storage import seal

        seal(cache, key="wrong key", metadata=read_json(cache / "index.json")["metadata"])
    catalog = build_plot_catalog(root, value)
    assert not catalog["control_spectra"]["available"]
    assert catalog["control_spectra"]["counts"] == {}
    assert catalog["control_spectra"]["issues"]
    assert not catalog["time_only_adc"]["available"]
    assert catalog["time_only_adc"]["counts"] == []
    assert not plot_document(catalog, "pd_time_only")["available"]
    assert catalog["controls"] == original["controls"]
    assert catalog["multiplicity_dt"] == original["multiplicity_dt"]
    for key in ("accidental_prompt", "accidental_delayed", "shift_prompt_shape"):
        doc = plot_document(catalog, key)
        assert not doc["available"] and doc["energy_lookup_issues"]
    for key in ("dt", "accidental", "multiplicity_dt"):
        assert plot_document(catalog, key)["available"]


def test_entry_identity_nonzero_offset_time_and_half_open_energy_window():
    records = {
        "entry_index": np.array([7, 8, 9]),
        "local_ns": np.array([0, 10, 20]),
        "energy_value": np.array([2.0, 4.0, 6.0]),
        "energy_status": np.zeros(3, dtype=np.uint8),
    }
    segment = {"entry_start": 7, "entry_stop": 10}
    batch = pa.record_batch({"prompt_entry": [9, 7, 8], "prompt_source_ns": [20, 0, 10]})
    selected = np.ones(3, dtype=bool)
    assert _energy_hist(batch, selected, records, segment, "prompt", [2, 4, 7]).tolist() == [1, 2]
    for entries, times, edges, match in (
        ([10], [20], [2, 4, 7], "outside its bound segment"),
        ([9], [10], [2, 4, 7], "source time"),
        ([9], [20], [2, 4, 6], "outside the saved selection"),
    ):
        wrong = pa.record_batch({"prompt_entry": entries, "prompt_source_ns": times})
        with pytest.raises(ValueError, match=match):
            _energy_hist(wrong, np.array([True]), records, segment, "prompt", edges)


def test_isolated_multiplicity_rejection_is_partitioned(spec, tmp_path):
    spec = spec.validated_replace(
        config=spec.config.validated_replace(
            multiplicity=spec.config.multiplicity.validated_replace(
                before_prompt_ns=0,
                after_delayed_ns=15_000_000,
            ),
        )
    )
    root = tmp_path / "isolated"
    assert run_pipeline(spec, root)["state"] == "complete"
    catalog = build_plot_catalog(root, open_result(root))
    counts = catalog["multiplicity_dt"]
    assert sum(counts["rejected"]) > 0
    np.testing.assert_array_equal(
        counts["before"], np.array(counts["accepted"]) + counts["rejected"]
    )


def test_empty_shift_and_signed_export_remain_honest(completed, tmp_path):
    root, value = completed
    catalog = build_plot_catalog(root, value)
    shifts = [k for k in catalog["control_spectra"]["counts"] if k.startswith("shift_")]
    # A zero-count shift must not be presented as a unit-normalized flat spectrum.
    for name in shifts:
        catalog["control_spectra"]["counts"][name]["prompt"] = [0] * 80
    doc = plot_document(catalog, "shift_prompt_shape")
    assert not doc["available"] and doc["empty_shifts"] == shifts
    catalog = build_plot_catalog(root, value)
    for key in ("accidental_prompt", "accidental_delayed", "shift_prompt_shape", "multiplicity_dt"):
        doc = plot_document(catalog, key, bins=20)
        fig = Figure()
        FigureCanvasAgg(fig)
        draw_document(fig, doc, log=True)
        if key.startswith("accidental_"):
            assert fig.axes[1].get_yscale() == "linear"
        output = Path(export_document(doc, tmp_path / key, log=True))
        saved = json.loads((output / "data.json").read_text())
        assert saved["panels"] == doc["panels"]
        assert {p.name for p in output.iterdir()} == {
            f"{key}.png",
            f"{key}.pdf",
            "data.csv",
            "data.json",
        }
    assert all(not plot_document(None, key)["available"] for key in GUIDES)
