"""DAY4 schema3 adapter; preserve exact metadata separately from file identity."""

import hashlib
import json
import math

import numpy as np

from ibd_analysis.contracts import SCALAR_DTYPES

READER_VERSION = "s01-root-1.0.0"
ROOT_BRANCHES = tuple(k for k in SCALAR_DTYPES if k not in ("entry_index", "local_ns"))
TIMING_BRANCHES = ("SyncTime_TTT", "EventID", "BoardEventCounter", "ChannelMask", "RecordLength")

# Both the ROOT parameter/string and the embedded hardware declaration, when
# present, must agree. A missing declaration is not inferred from branch names.
EXPECTED_METADATA = {
    "WaveformDspSchema": ("waveform_dsp_schema", 3),
    "DspChargeWindowPreNs": ("dsp_charge_window_pre_ns", 20),
    "DspChargeWindowPostNs": ("dsp_charge_window_post_ns", 40),
    "DspChargeWindowSamples": ("dsp_charge_window_samples", 30),
    "DspChargeAnchor": ("dsp_charge_anchor", "polarity_corrected_peak"),
    "DspShortChargeSemantics": ("dsp_short_charge_semantics", "alias_of_charge"),
    "DspPulseTimeSemantics": ("dsp_pulse_time_semantics", "polarity_corrected_peak_sample"),
    "TriggerTimeTagRawLsb_ns": ("trigger_time_tag_raw_lsb_ns", 8),
    "TriggerTimeTagObservableResolution_ns": ("trigger_time_tag_observable_resolution_ns", 16),
    "ADCSamplePeriod_ns": ("adc_sample_period_ns", 2),
}


class RootInputError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def strict_json(text: str) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    data = json.loads(text, object_pairs_hook=unique)
    json.dumps(data, allow_nan=False)
    if not isinstance(data, dict):
        raise ValueError("metadata must be a JSON object")
    return data


def latest_tree(root):
    cycles = sorted(
        int(key.rsplit(";", 1)[1])
        for key in root.keys(recursive=False, cycle=True)
        if key.rsplit(";", 1)[0] == "phys_tree"
    )
    if not cycles:
        raise RootInputError("missing_tree", "phys_tree is missing")
    tree = root[f"phys_tree;{cycles[-1]}"]
    if tree.classname != "TTree" or tree.num_entries <= 0:
        raise RootInputError("invalid_tree", "latest phys_tree must be a nonempty TTree")
    for name in ROOT_BRANCHES:
        if name not in tree:
            raise RootInputError("missing_branch", f"missing scalar branch: {name}")
        try:
            dtype = tree[name].interpretation.numpy_dtype.newbyteorder("=")
        except AttributeError as error:
            raise RootInputError(
                "branch_type", f"{name}: unsupported scalar interpretation"
            ) from error
        allowed = {np.dtype(SCALAR_DTYPES[name])}
        if name == "EventID":
            allowed.add(np.dtype("uint32"))
        if dtype not in allowed:
            raise RootInputError("branch_type", f"{name}: incompatible scalar type {dtype}")
    return tree, tuple(cycles)


def read_metadata(root, *, sidecar_directory=None) -> dict:
    parameters, strings, classes = {}, {}, root.classnames(recursive=False, cycle=False)
    for name, classname in classes.items():
        if classname.startswith("TParameter<"):
            parameters[name] = root[name].member("fVal")
        elif classname == "TObjString":
            strings[name] = str(root[name])
    external = None
    if "RunMetadata" not in strings and sidecar_directory is not None:
        from .sidecars import bound_sidecar

        try:
            run, external = bound_sidecar(root.file.file_path, strings, sidecar_directory)
        except (OSError, KeyError, ValueError) as error:
            raise RootInputError("external_metadata", str(error)) from error
    try:
        run = strict_json(strings["RunMetadata"]) if external is None else run
    except (KeyError, ValueError) as error:
        raise RootInputError("run_metadata", f"missing/malformed RunMetadata: {error}") from error
    hardware = run.get("hardware", {})
    if not isinstance(hardware, dict):
        raise RootInputError("run_metadata", "hardware must be an object")
    for name, (key, expected) in EXPECTED_METADATA.items():
        values = [
            mapping[k]
            for mapping, k in ((parameters, name), (strings, name), (hardware, key))
            if k in mapping
        ]
        if not values or any(isinstance(v, bool) or v != expected for v in values):
            raise RootInputError(
                "dsp_timing_schema", f"{name}: expected {expected!r}; found {values!r}"
            )
    for key in ("acquisition_start_unix_time", "acquisition_end_unix_time", "run_number"):
        if key in run and (type(run[key]) is not int or run[key] < 0):
            raise RootInputError("run_metadata", f"{key} must be a nonnegative integer")
    if (
        "acquisition_start_unix_time" in run
        and "acquisition_end_unix_time" in run
        and run["acquisition_end_unix_time"] < run["acquisition_start_unix_time"]
    ):
        raise RootInputError("wall_clock", "acquisition end precedes start")
    if "RunNumber" in parameters and parameters["RunNumber"] != run.get("run_number"):
        raise RootInputError("run_number", "ROOT and RunMetadata run numbers disagree")
    config = strings.get("RunConfigExact")
    digest = strings.get("RunConfigSha256")
    status = verify_text_hash(config, digest)
    metadata_status = (
        verify_text_hash(strings["RunMetadata"], strings.get("RunMetadataSha256"))
        if external is None
        else "absent"
    )
    if metadata_status == "mismatch":
        raise RootInputError("metadata_hash_mismatch", "exact RunMetadata SHA256 mismatch")
    if digest and run.get("config_sha256", digest) != digest:
        raise RootInputError("config_hash_mismatch", "RunMetadata and ROOT config digests disagree")
    # Keep acquisition binary and ROOT producer binary separate in the original metadata.
    result = {
        "parameters": parameters,
        "strings": strings,
        "run_metadata": run,
        "metadata_hash_verification": metadata_status,
        "config_hash_verification": status,
    }
    if external is not None:
        result["external_metadata"] = external
    json.dumps(result, allow_nan=False)
    return result


def verify_text_hash(snapshot: str | None, digest: str | None) -> str:
    if snapshot is None and digest is None:
        return "absent"
    if digest is not None:
        import re

        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise RootInputError("invalid_digest", "embedded SHA256 must be lowercase hex")
    if snapshot is None or digest is None:
        return "unverified"
    return (
        "verified" if hashlib.sha256(snapshot.encode("utf-8")).hexdigest() == digest else "mismatch"
    )


def validate_timing_metadata(metadata: dict, scan: dict) -> None:
    params, run = metadata["parameters"], metadata["run_metadata"]
    timing = run.get("timing_summary", {})
    exact = [
        (params, "RecordedEvents_count", scan["entries"]),
        (run, "recorded_events", scan["entries"]),
        (timing, "first_extended_ttt", scan["first_ttt"]),
        (timing, "last_extended_ttt", scan["last_ttt"]),
    ]
    for source, key, expected in exact:
        if key in source and (type(source[key]) is not int or source[key] != expected):
            raise RootInputError("timing_metadata_mismatch", f"{key}: {source[key]} != {expected}")
    # A reset/gap makes segment elapsed differ from a naive whole-file endpoint span.
    if not scan["boundaries"]:
        values = [
            (params, "RealTime_sec", scan["elapsed_ns"] / 1e9, 1e-8),
            (timing, "elapsed_time_sec", scan["elapsed_ns"] / 1e9, 1e-6),
            (params, "RecordedWindowSum_sec", scan["recorded_window_ns"] / 1e9, 1e-8),
            (timing, "recorded_window_sum_sec", scan["recorded_window_ns"] / 1e9, 1e-8),
        ]
        for source, key, expected, tolerance in values:
            if key in source and (
                type(source[key]) not in (int, float)
                or not math.isclose(source[key], expected, rel_tol=0, abs_tol=tolerance)
            ):
                raise RootInputError(
                    "timing_metadata_mismatch", f"{key}: {source[key]} != {expected}"
                )
