import json
import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ibd_analysis.io.cache import sha256_file
from ibd_analysis.jobs.access import chart_payload, open_result
from ibd_analysis.jobs.pipeline import run_pipeline
from ibd_analysis.reporting import export_result, verify_export
from ibd_analysis.reporting.csvio import verify_candidates, write_candidates


def test_csv_integer_null_and_string_roundtrip(tmp_path):
    table = pa.table(
        {
            "u64": pa.array([2**64 - 1, 2**53 + 1, None], type=pa.uint64()),
            "i64": pa.array([-(2**63), 2**63 - 1, None], type=pa.int64()),
            "source": pa.array([{"id": r"\N"}, {"id": 'line,\nquote"'}, None]),
            "nullable": pa.array([None, 0.0, 0.1]),
            "flag": pa.array([True, False, None]),
        }
    )
    parquet, csv, schema = [tmp_path / n for n in ("data.parquet", "data.csv", "schema.json")]
    pq.write_table(table, parquet)
    assert write_candidates(parquet, csv, schema) == 3
    assert verify_candidates(parquet, csv, schema) == 3
    assert str(2**64 - 1) in csv.read_text()
    csv.write_text(csv.read_text().replace(str(2**53 + 1), str(2**53)))
    with pytest.raises(ValueError, match="values differ"):
        verify_candidates(parquet, csv, schema)


def test_bundle_reopen_missing_sources_and_corruption(spec, tmp_path):
    source, target = tmp_path / "complete", tmp_path / "bundle"
    assert run_pipeline(spec, source)["state"] == "complete"
    before = {str(p.relative_to(source)): sha256_file(p) for p in source.rglob("*") if p.is_file()}
    output = export_result(source, target)
    assert output["candidate_count"] == 4
    saved, reopened = open_result(source), open_result(target)
    assert saved["result"] == reopened["result"]
    assert saved["background"] == reopened["background"]
    assert before == {
        str(p.relative_to(source)): sha256_file(p) for p in source.rglob("*") if p.is_file()
    }
    plot = json.loads((target / "plot_data.json").read_text())
    chart = chart_payload(source)
    assert plot["dt"]["data"]["counts"] == chart["dt_y"]
    assert sum(plot["charge"]["data"]["prompt"]) == 4
    assert len(list((target / "figures").glob("*.png"))) == 8
    assert len(list((target / "figures").glob("*.pdf"))) == 8
    assert "DAQ live time unknown" in (target / "report.md").read_text()
    assert "uncalibrated" in (target / "report.md").read_text()
    for f in spec.manifest.files:
        Path(f.input_fingerprint.path).unlink()
    shutil.rmtree(spec.cache_directory)
    portable = open_result(target)
    assert portable["result"] == saved["result"] and portable["notices"]
    assert verify_export(target)["status"] == "pass"
    with pytest.raises(ValueError, match="new directory"):
        export_result(source, target)
    (target / "candidates.csv").write_text("damaged\n")
    with pytest.raises(ValueError, match="checksum"):
        verify_export(target)


def test_export_failure_never_publishes(spec, tmp_path, monkeypatch):
    source, target = tmp_path / "complete", tmp_path / "bundle"
    assert run_pipeline(spec, source)["state"] == "complete"
    from ibd_analysis.reporting import bundle

    def broken(*args):
        raise OSError("fixture simulated disk/plot failure")

    monkeypatch.setattr(bundle, "make_plots", broken)
    with pytest.raises(OSError, match="simulated"):
        export_result(source, target)
    assert not target.exists()
    assert not list(tmp_path.glob(".ibd-export-*"))
    with pytest.raises(ValueError, match="new directory"):
        export_result(source, source / "nested")
    partial = tmp_path / "incomplete.work"
    partial.mkdir()
    with pytest.raises((ValueError, OSError)):
        export_result(partial, target)


def test_zero_candidates_keeps_unknown_normalization(spec, tmp_path):
    from ibd_analysis.contracts import EnergyWindow

    config = spec.config.validated_replace(prompt=EnergyWindow(low=1e7, high=2e7))
    source, target = tmp_path / "empty", tmp_path / "empty_export"
    assert run_pipeline(spec.validated_replace(config=config), source)["state"] == "complete"
    assert export_result(source, target)["candidate_count"] == 0
    assert verify_export(target)["status"] == "pass"
    plots = json.loads((target / "plot_data.json").read_text())
    assert sum(plots["dt"]["data"]["counts"]) == 0
    assert '"daq_live_time_s": null' in (target / "summary.json").read_text()
