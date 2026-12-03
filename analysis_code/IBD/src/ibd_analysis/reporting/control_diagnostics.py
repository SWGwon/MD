"""Saved control distributions with optional, provenance-checked energy lookup.

The reference macros' spectrum and multiplicity comparisons are useful without
adopting their pairing, calibration, window normalization, or fit assumptions.
"""

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from ibd_analysis.contracts import CutFlag
from ibd_analysis.io.cache import stat_signature
from ibd_analysis.jobs.storage import inspect, read_json

from .time_pair_diagnostics import time_pair_histogram


def _energy_records(root, binding_name, segment, config, index):
    if binding_name not in index["files"]:
        raise ValueError("segment binding is not sealed in the result")
    binding = read_json(root / binding_name)
    if binding["segment_id"] != segment["segment_id"]:
        raise ValueError("feature binding segment mismatch")
    cache = Path(binding["feature_cache"])
    path = cache / "records.parquet"
    before = stat_signature(path)
    saved = inspect(cache, binding["keys"]["features"])
    provenance = saved["metadata"]["provenance"]
    if (
        "records.parquet" not in saved["files"]
        or provenance != binding["provenance"]
        or provenance["segment"] != segment
        or provenance["config"] != config
    ):
        raise ValueError("feature energy provenance differs from the saved selection")
    table = pq.read_table(
        path,
        columns=[
            "entry_index",
            "local_ns",
            "SyncTime_TTT",
            "qsum_adc_sample",
            "energy_value",
            "energy_status",
        ],
        use_threads=False,
    )
    if before != stat_signature(path):
        raise ValueError("feature records changed while reading")
    arrays = {name: table[name].to_numpy() for name in table.column_names}
    entries = arrays["entry_index"]
    if entries.dtype.kind not in "iu" or not np.array_equal(
        entries, np.arange(segment["entry_start"], segment["entry_stop"], dtype=np.int64)
    ):
        raise ValueError("feature source entries are incomplete or reordered")
    return arrays, {
        "segment_id": segment["segment_id"],
        "file_sha256": segment["file_sha256"],
        "feature_key": saved["key"],
        "records_sha256": saved["files"]["records.parquet"],
        "records_path": str(path),
    }


def _energy_hist(batch, selected, records, segment, role, edges):
    entries = batch.column(f"{role}_entry").to_numpy()[selected]
    if entries.dtype.kind not in "iu" or np.any(
        (entries < segment["entry_start"]) | (entries >= segment["entry_stop"])
    ):
        raise ValueError("control source entry is outside its bound segment")
    positions = entries.astype(np.int64) - segment["entry_start"]
    if not np.array_equal(
        records["local_ns"][positions],
        batch.column(f"{role}_source_ns").to_numpy()[selected],
    ):
        raise ValueError("control source time differs from feature records")
    energy = records["energy_value"][positions]
    if np.any(records["energy_status"][positions] != 0) or np.any(
        ~np.isfinite(energy) | (energy < edges[0]) | (energy >= edges[-1])
    ):
        raise ValueError("accepted control energy is invalid or outside the saved selection")
    return np.histogram(energy, edges)[0]


def build_control_catalog(root, value, index, dt_edges, energy_edges, adc_edges):
    """Read sealed control tables in batches and at most one segment's features.

    Missing or changed external caches disable the *whole* energy comparison;
    the portable time/multiplicity plots still use only sealed result tables.
    """
    config = value["result"]["config"]
    order = value["background"]["opportunity_order"]
    bins = len(dt_edges) - 1
    controls, coverage, multiplicity = {}, {}, {}
    spectra = {
        name: {role: np.zeros(bins, dtype=np.int64) for role in energy_edges} for name in order
    }
    evidence, issues = [], []
    time_counts = np.zeros((bins, bins), dtype=np.int64)
    time_totals = dict(generated=0, plotted=0, missing=0, outside=0)
    time_evidence, time_issues, time_coverage = [], [], set()
    groups = {}
    for name in sorted(index["files"]):
        path = Path(name)
        if path.suffix == ".parquet" and path.parent.name == "controls":
            groups.setdefault(path.parents[2], []).append(path)
        elif path.name == "binding.json" and path.parent.parent.name == "segments":
            groups.setdefault(path.parent, [])
    segments = {s["segment_id"]: s for s in value["manifest"]["segments"]}
    for directory, paths in groups.items():
        binding_name = str(directory / "binding.json")
        if binding_name not in index["files"]:
            raise ValueError("control segment binding is not sealed in the result")
        binding = read_json(root / binding_name)
        segment = segments[binding["segment_id"]]
        records = None
        try:
            records, proof = _energy_records(root, binding_name, segment, config, index)
            evidence.append(proof)
        except (OSError, ValueError, KeyError) as exc:
            issues.append({"segment_id": segment["segment_id"], "reason": str(exc)})
            time_issues.append({"segment_id": segment["segment_id"], "reason": str(exc)})
        if records is not None:
            try:
                hist, totals, pair_proof = time_pair_histogram(
                    root, directory, records, segment, config, index, adc_edges
                )
                time_counts += hist
                for key, count in totals.items():
                    time_totals[key] += count
                time_evidence.append({**proof, **pair_proof})
                time_coverage.add(segment["segment_id"])
            except (OSError, ValueError, KeyError) as exc:
                time_issues.append({"segment_id": segment["segment_id"], "reason": str(exc)})
        for path in paths:
            name = path.stem
            seen = coverage.setdefault(name, set())
            if segment["segment_id"] in seen:
                raise ValueError("duplicate control table for a segment")
            seen.add(segment["segment_id"])
            hist = controls.setdefault(name, np.zeros(bins, dtype=np.int64))
            columns = ["accepted", "view_dt_ns"]
            if name == "forward":
                columns += ["failed_mask", "control_membership"]
            if name in spectra and records is not None:
                columns += [
                    "prompt_entry",
                    "delayed_entry",
                    "prompt_source_ns",
                    "delayed_source_ns",
                ]
            for batch in pq.ParquetFile(root / path).iter_batches(
                columns=columns, batch_size=65536, use_threads=False
            ):
                selected = batch.column("accepted").to_numpy(zero_copy_only=False)
                dt = batch.column("view_dt_ns").to_numpy() / 1000
                if np.any(~np.isfinite(dt) | (dt < dt_edges[0]) | (dt >= dt_edges[-1])):
                    raise ValueError("control times outside the saved time window")
                hist += np.histogram(dt[selected], dt_edges)[0]
                if name == "forward":
                    mask = batch.column("failed_mask").to_numpy()
                    member = batch.column("control_membership").to_numpy(zero_copy_only=False)
                    relaxed = int(CutFlag.MULTIPLICITY | CutFlag.SHARED_EVENT)
                    before = ((mask.astype(np.int64) & ~relaxed) == 0) & member
                    if np.any(selected != ((mask == 0) & member)):
                        raise ValueError("forward accepted state differs from saved failure mask")
                    for key, keep in (
                        ("before", before),
                        ("accepted", selected),
                        ("rejected", before & ~selected),
                    ):
                        multiplicity.setdefault(key, np.zeros(bins, dtype=np.int64))[:] += (
                            np.histogram(dt[keep], dt_edges)[0]
                        )
                if name in spectra and records is not None:
                    try:
                        for role, edges in energy_edges.items():
                            spectra[name][role] += _energy_hist(
                                batch, selected, records, segment, role, edges
                            )
                    except ValueError as exc:
                        issues.append({"segment_id": segment["segment_id"], "reason": str(exc)})
                        records = None
    complete = all(coverage.get(name, set()) == set(segments) for name in order)
    if not complete:
        issues.append({"reason": "matched forward/shift tables do not cover all saved segments"})
    if time_coverage != set(segments):
        time_issues.append({"reason": "time-pair data do not cover all saved segments"})
    expected = next(
        (r["entered"] for r in value["result"]["cutflow"] if r["stage"] == "pairs.input_time"),
        None,
    )
    if expected != time_totals["generated"]:
        time_issues.append({"reason": "time-pair total differs from the saved input cutflow"})
    return {
        "time_only_adc": {
            "available": not time_issues,
            "counts": time_counts.tolist() if not time_issues else [],
            "totals": time_totals if not time_issues else {},
            "edges": adc_edges.tolist(),
            "evidence": time_evidence,
            "issues": time_issues,
        },
        "controls": {k: v.tolist() for k, v in controls.items()},
        "complete_controls": complete,
        "multiplicity_dt": {k: v.tolist() for k, v in multiplicity.items()}
        if coverage.get("forward", set()) == set(segments)
        else {},
        "control_spectra": {
            "available": complete and not issues,
            "counts": {k: {r: h.tolist() for r, h in v.items()} for k, v in spectra.items()}
            if complete and not issues
            else {},
            "feature_evidence": evidence,
            "issues": issues,
            "population": "accepted block-matched forward and off-time pairs",
        },
    }
