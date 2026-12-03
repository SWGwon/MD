"""Read-only adapters for the 20260909 in-band products; no new pair selection."""

import csv
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ibd_analysis.contracts import ArtifactRef, SourceEventRef, candidate_pair_id, content_hash

from .raw import VerifiedFiles, file_sha256

LEGACY_ALGORITHM = "legacy_coincident_veto_20260909"
LEGACY_DEFINITION = (
    "OR of CH2/CH3 max(Baseline-waveform) >= threshold inside inclusive "
    "+/-100 ns of mean main-PMT global peak. Main CH0/1 hardware-triggered "
    "events; no standalone-veto trigger stream."
)
CANDIDATE_COLUMNS = (
    "file_index",
    "prompt_index",
    "delayed_index",
    "dt_ns",
    "isolated",
    "q_prompt",
    "q_delayed",
    "asym_prompt",
    "asym_delayed",
    "npe_prompt",
    "npe_delayed",
)


def artifact_for(path, *, rows=None):
    path = Path(path).resolve()
    return ArtifactRef(
        path=str(path),
        sha256=file_sha256(path),
        format=path.suffix.removeprefix(".")
        if path.suffix in (".json", ".npz", ".parquet")
        else "other",
        rows=rows,
    )


def checked_integer(value, *, upper, label):
    if isinstance(value, (bool, np.bool_)):
        raise ValueError(f"{label}: boolean is not an ID")
    if isinstance(value, (float, np.floating)):
        if not np.isfinite(value) or value != np.floor(value) or abs(value) > 2**53 - 1:
            raise ValueError(f"{label}: unsafe/nonintegral legacy float ID")
    elif not isinstance(value, (int, np.integer)):
        raise ValueError(f"{label}: integer required")
    result = int(value)
    if not 0 <= result < upper:
        raise ValueError(f"{label}: outside source range")
    return result


class LegacyInputs:
    def __init__(
        self,
        input_metadata: ArtifactRef,
        historical_fingerprints: ArtifactRef,
        sources,
        *,
        historical_data_root,
    ):
        self.files = VerifiedFiles()
        for artifact in (input_metadata, historical_fingerprints):
            self.files.check(artifact.path, artifact.sha256)
        self.metadata_artifact = input_metadata
        self.fingerprint_artifact = historical_fingerprints
        self.metadata = json.loads(Path(input_metadata.path).read_text())
        old = json.loads(Path(historical_fingerprints.path).read_text())
        self.historical = {row["file"]: row for row in old}
        if len(self.historical) != len(old):
            raise ValueError("duplicate historical file mapping")
        self.sources = {source.input_fingerprint.sha256: source for source in sources}
        self.historical_data_root = Path(historical_data_root)
        self.by_index = {}
        for index, row in enumerate(self.metadata):
            fingerprint = self.historical.get(row["file"])
            if fingerprint is None:
                raise ValueError("input metadata lacks a historical source fingerprint")
            source = self.sources.get(fingerprint["sha256"])
            if source is None:
                continue  # e.g. DAY3 files explicitly outside the current manifest
            self.files.check(source.input_fingerprint.path, fingerprint["sha256"])
            cycle = f"/{source.tree_name};{source.tree_cycle}"
            if (
                fingerprint["root_latest_cycle"] != cycle
                or row["entries"] != source.entry_count
                or fingerprint["bytes"] != source.input_fingerprint.size_bytes
            ):
                raise ValueError("historical source cycle/entry count/size mismatch")
            self.by_index[index] = source
        self.dependency_hash = content_hash([input_metadata.sha256, historical_fingerprints.sha256])

    def resolve(self, file_index, entry):
        index = checked_integer(file_index, upper=len(self.metadata), label="file_index")
        source = self.by_index.get(index)
        if source is None:
            raise ValueError("legacy file_index is outside selected, fingerprint-matched sources")
        entry = checked_integer(entry, upper=source.entry_count, label="entry_index")
        return SourceEventRef.create(
            source.input_fingerprint.sha256, source.tree_cycle, entry, tree_name=source.tree_name
        )

    def index_for_source(self, source):
        matches = [i for i, value in self.by_index.items() if value.file_id == source.file_id]
        if len(matches) != 1:
            raise ValueError("source must map to exactly one historical input index")
        return matches[0]


class LegacyTagCache:
    def __init__(self, artifact, report_artifact, inputs, source, batches, *, channel_csv=None):
        self.artifact = artifact
        self.source = source
        self.segments = set()
        files = inputs.files
        files.check(artifact.path, artifact.sha256)
        files.check(report_artifact.path, report_artifact.sha256)
        report = json.loads(Path(report_artifact.path).read_text())
        if report.get("definition") != LEGACY_DEFINITION:
            raise ValueError("legacy algorithm/window definition mismatch")
        index = inputs.index_for_source(source)
        previous = inputs.metadata[index]
        historical = inputs.historical[previous["file"]]
        if report.get("file") != previous["file"] or report.get("entries") != source.entry_count:
            raise ValueError("legacy report source/row count mismatch")
        with np.load(artifact.path, allow_pickle=False) as cache:
            arrays = {
                name: cache[name].copy()
                for name in ("tag30", "tag123", "ch2_tag30", "ch3_tag30", "event_id", "ttt")
            }
            if str(cache["source_root"].item()) != str(
                inputs.historical_data_root / previous["file"]
            ):
                raise ValueError("legacy cache historical source path mismatch")
            if (
                int(cache["source_root_size"]) != historical["bytes"]
                or int(cache["source_root_mtime_ns"]) != historical["mtime_ns"]
            ):
                raise ValueError("legacy cache historical source metadata mismatch")
        n = source.entry_count
        if artifact.rows is not None and artifact.rows != n:
            raise ValueError("legacy artifact row count mismatch")
        for name, array in arrays.items():
            if array.shape != (n,):
                raise ValueError("legacy array row count mismatch")
            if name.startswith(("tag", "ch")) and array.dtype != np.bool_:
                raise ValueError("legacy tag arrays must be stored booleans")
        if arrays["event_id"].dtype.kind != "u" or arrays["ttt"].dtype != np.uint64:
            raise ValueError("legacy event ID/TTT must be unsigned integer arrays")
        if not np.array_equal(arrays["tag30"], arrays["ch2_tag30"] | arrays["ch3_tag30"]):
            raise ValueError("legacy channel OR mismatch")
        for threshold in (30, 123):
            if int(arrays[f"tag{threshold}"].sum()) != report.get(f"new_tag{threshold}"):
                raise ValueError("legacy report tag count mismatch")
        if np.any(arrays["tag123"] & ~arrays["tag30"]):
            raise ValueError("legacy 123 ADC tags cannot exceed 30 ADC tags")
        corrections = {}
        if channel_csv is not None:
            files.check(channel_csv.path, channel_csv.sha256)
            with Path(channel_csv.path).open(newline="") as stream:
                for row in csv.DictReader(stream):
                    entry = checked_integer(int(row["entry"]), upper=n, label="CSV entry")
                    ch = int(row["channel"])
                    if ch not in (2, 3) or (entry, ch) in corrections:
                        raise ValueError("duplicate or invalid legacy channel correction")
                    if row["tag123"] not in ("True", "False"):
                        raise ValueError("invalid CSV tag123 boolean")
                    corrections[entry, ch] = row
        channels123 = {ch: np.zeros(n, dtype=bool) for ch in (2, 3)}
        cursor = 0
        consumed = set()
        for batch in batches:
            if batch.segment.file_id != source.file_id or batch.entry_start != cursor:
                raise ValueError("legacy validation requires contiguous full source batches")
            self.segments.add(batch.segment.segment_id)
            a = batch.columns
            start, stop = batch.entry_start, batch.entry_stop
            if not np.array_equal(
                arrays["event_id"][start:stop], a["EventID"]
            ) or not np.array_equal(arrays["ttt"][start:stop], a["SyncTime_TTT"]):
                raise ValueError("legacy cache source EventID/TTT mapping mismatch")
            if np.any((a["ChannelMask"] & 15) != 15):
                raise ValueError("historical bool tags require all four recorded channels")
            if channel_csv is not None:
                pm = (a["PulseStart_T0_CH0"] + a["PulseStart_T0_CH1"]) / 2
                for ch in (2, 3):
                    height = a[f"PulseHeight_CH{ch}"]
                    peak = a[f"PulseStart_T0_CH{ch}"]
                    inside = abs(peak - pm) <= 100
                    rebuilt30 = (height >= 30) & inside
                    rebuilt123 = (height >= 123) & inside
                    for local in np.flatnonzero(arrays[f"ch{ch}_tag30"][start:stop] & ~rebuilt30):
                        entry = start + int(local)
                        row = corrections.get((entry, ch))
                        if row is None or inside[local] or height[local] < 30:
                            raise ValueError("missing/inconsistent legacy channel correction")
                        if float(row["main_mean_peak_ns"]) != pm[local] or not np.isclose(
                            float(row["global_height_adc"]), height[local], atol=1e-8, rtol=0
                        ):
                            raise ValueError("CSV/source scalar mapping mismatch")
                        inband = float(row["window_max_adc"])
                        if (
                            not np.isfinite(inband)
                            or inband < 30
                            or inband > height[local] + 1e-8
                            or (row["tag123"] == "True") != (inband >= 123)
                        ):
                            raise ValueError("CSV in-band threshold evidence mismatch")
                        rebuilt30[local] = True
                        rebuilt123[local] = inband >= 123
                        consumed.add((entry, ch))
                    if not np.array_equal(rebuilt30, arrays[f"ch{ch}_tag30"][start:stop]):
                        raise ValueError("legacy per-channel tag30/source mismatch")
                    channels123[ch][start:stop] = rebuilt123
            cursor = stop
        if cursor != n:
            raise ValueError("legacy cache validation did not cover every source entry")
        if channel_csv is not None:
            if consumed != set(corrections) or not np.array_equal(
                channels123[2] | channels123[3], arrays["tag123"]
            ):
                raise ValueError("legacy reconstructed channel123/OR correction mismatch")
        for array in (*arrays.values(), *channels123.values()):
            array.setflags(write=False)
        self.arrays = arrays
        self.channels123 = channels123 if channel_csv is not None else None
        self.dependency_hash = content_hash(
            {
                "algorithm": LEGACY_ALGORITHM,
                "thresholds_adc": [30, 123],
                "inclusive_half_width_ns": 100,
                "source_sha256": source.input_fingerprint.sha256,
                "inputs": inputs.dependency_hash,
                "cache": artifact.sha256,
                "report": report_artifact.sha256,
                "channel_csv": channel_csv.sha256 if channel_csv else None,
            }
        )
        self.raw_revalidated = False

    def signals_for(self, segment_id, columns, veto):
        if (
            veto.mode != "legacy_inband_veto"
            or veto.legacy_algorithm != LEGACY_ALGORITHM
            or veto.inband_half_width_ns != 100
            or veto.ch2_threshold_adc != veto.ch3_threshold_adc
            or veto.ch2_threshold_adc not in (30, 123)
        ):
            raise ValueError("fixed legacy tags cannot be reused for a new mode/threshold/window")
        if segment_id not in self.segments:
            raise ValueError("legacy cache segment mismatch")
        idx = columns["entry_index"]
        if (
            np.any(idx < 0)
            or np.any(idx >= self.source.entry_count)
            or not np.array_equal(self.arrays["ttt"][idx], columns["SyncTime_TTT"])
        ):
            raise ValueError("legacy requested entry/TTT mismatch")
        if veto.ch2_threshold_adc == 123:
            if self.channels123 is None:
                raise ValueError("legacy tag123 has no per-channel evidence without verified CSV")
            return {ch: self.channels123[ch][idx].astype(np.uint8) for ch in (2, 3)}
        return {ch: self.arrays[f"ch{ch}_tag30"][idx].astype(np.uint8) for ch in (2, 3)}


@dataclass(frozen=True)
class LegacyCandidate:
    pair_id: str
    prompt: SourceEventRef
    delayed: SourceEventRef
    dt_ns: int
    isolated: bool
    legacy_values: tuple[float, ...]
    algorithm: str
    selection_definition: str
    dependency_hash: str
    nominal_npe_per_adc_sample: float | None


def iter_candidates(
    artifact, inputs, *, selection_definition, algorithm=LEGACY_ALGORITHM, record_resolver=None
):
    """Import historical rows; they are not CandidatePair selection results for a new config."""
    if not selection_definition.strip() or algorithm != LEGACY_ALGORITHM:
        raise ValueError("explicit historical algorithm and selection/window definition required")
    inputs.files.check(artifact.path, artifact.sha256)
    with np.load(artifact.path, allow_pickle=False) as cache:
        rows = cache["candidates"]
        if "columns" in cache and tuple(cache["columns"].tolist()) != CANDIDATE_COLUMNS:
            raise ValueError("legacy candidate column order/names mismatch")
        nominal_scale = (
            float(cache["npe_per_adc_sample"]) if "npe_per_adc_sample" in cache else None
        )
        if nominal_scale is not None and (not np.isfinite(nominal_scale) or nominal_scale <= 0):
            raise ValueError("invalid nominal NPE conversion scale")
    if (
        rows.ndim != 2
        or rows.shape[1] != 11
        or rows.dtype != np.float64
        or (artifact.rows is not None and len(rows) != artifact.rows)
    ):
        raise ValueError("legacy candidate schema or row count mismatch")
    if not np.isfinite(rows).all():
        raise ValueError("nonfinite legacy candidate values")
    if nominal_scale is not None and not np.allclose(
        rows[:, 9:11], rows[:, 5:7] * nominal_scale, rtol=1e-12, atol=1e-10
    ):
        raise ValueError("legacy nominal NPE values disagree with the stored scale")
    dependency = content_hash(
        [
            artifact.sha256,
            inputs.dependency_hash,
            algorithm,
            selection_definition,
            CANDIDATE_COLUMNS,
        ]
    )
    seen = set()
    for row in rows:
        prompt = inputs.resolve(row[0], row[1])
        delayed = inputs.resolve(row[0], row[2])
        if delayed.entry_index <= prompt.entry_index:
            raise ValueError("legacy forward pair is not ordered")
        dt = checked_integer(row[3], upper=2**63, label="dt_ns")
        if dt == 0 or row[4] not in (0, 1):
            raise ValueError("legacy dt/isolated encoding invalid")
        pair_id = candidate_pair_id(prompt.source_id, delayed.source_id)
        if pair_id in seen:
            raise ValueError("duplicate legacy candidate source pair")
        seen.add(pair_id)
        if record_resolver is not None:
            p, d = record_resolver(prompt.source_id), record_resolver(delayed.source_id)
            if (
                p.source != prompt
                or d.source != delayed
                or p.segment_id != d.segment_id
                or (int(d.ttt) - int(p.ttt)) * 8 != dt
            ):
                raise ValueError("legacy candidate source record/TTT mismatch")
        yield LegacyCandidate(
            pair_id,
            prompt,
            delayed,
            dt,
            bool(row[4]),
            tuple(row[5:]),
            algorithm,
            selection_definition,
            dependency,
            nominal_scale,
        )
