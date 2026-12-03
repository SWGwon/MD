"""Portable truck profiles and input preparation for the shared run pipeline."""

import glob
from pathlib import Path

from ibd_analysis.background import BackgroundConfig
from ibd_analysis.contracts import AnalysisConfig, EnergyWindow, MultiplicityConfig, VetoConfig
from ibd_analysis.contracts.pulse import PsdSelection, WaveformAnalysis
from ibd_analysis.io.cache import atomic_json
from ibd_analysis.io.manifest import ManifestBuilder

REFERENCE = Path(__file__).resolve().parents[1] / "resources/truck_source_reference.json"


def truck_profile(reference=None, *, mode="gamma_score", isolated=False):
    model = PsdSelection.read_json(reference or REFERENCE) if mode != "time_only" else None
    if mode not in ("time_only", "gamma", "gamma_score"):
        raise ValueError("unknown truck role selection")
    model = (
        None
        if mode == "time_only"
        else model.validated_replace(
            delayed_role="gamma_score" if mode == "gamma_score" else "gamma"
        )
    )
    window = EnergyWindow(low=2000, high=50000)
    return AnalysisConfig(
        profile_name=f"truck_0p6_{mode}" + ("_isolated" if isolated else "_all_pairs"),
        waveform=WaveformAnalysis(),
        psd=model,
        psd_enabled=model is not None,
        dt_min_ns=2080,
        dt_max_ns=30000,
        prompt=window,
        delayed=window,
        veto=VetoConfig(
            ch2_threshold_adc=30,
            ch3_threshold_adc=30,
            threshold_basis="Recorded waveform peak, all records; historical truck setting",
            pre_ns=20000,
            post_ns=200000,
        ),
        quality=dict(max_main_peak_difference_ns=20),
        multiplicity=MultiplicityConfig(
            population="all_source_records",
            main_like_window=None,
            before_prompt_ns=200000,
            after_delayed_ns=200000,
            max_extra_events=0 if isolated else 2**63 - 1,
            shared_event_policy="reject" if isolated else "allow",
        ),
        final_selection="isolated" if isolated else "all_pairs",
        notes=(
            "charge = sqrt(Q0_220 * Q1_220) [ADC sample]; no sum or MeV calibration",
            "Source response selection is empirical; "
            "neither IBD purity nor efficiency is established",
            "Default coincidence window is 2.08 <= dt < 30 us; "
            "change explicitly for a long-tail study",
            "Use all three role profiles to see the effect of the gamma and empirical score cuts",
        ),
    )


def waveform_profile():
    """Uncalibrated exploratory defaults, independent of any source/dataset path."""
    return truck_profile(mode="time_only").validated_replace(
        profile_name="truck_waveform_exploratory",
        notes=(
            "charge = sqrt(Q0_220 * Q1_220) [ADC sample]; no sum or MeV calibration",
            "Exploratory charge/time/veto defaults; edit cuts for this measurement",
            "Waveform PSD is calculated; no source-derived role or score cut is applied",
        ),
    )


def prepare_truck(
    inputs, output, *, reference=None, label="truck", progress=None, metadata_directory=None
):
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(f"use a new input snapshot directory: {output}")
    paths = []
    for pattern in inputs:
        found = sorted(glob.glob(str(pattern)))
        if not found:
            raise ValueError(f"no input matches: {pattern}")
        paths.extend(Path(p).resolve() for p in found)
    if len(set(paths)) != len(paths):
        raise ValueError("duplicate inputs (possibly overlapping patterns)")
    if any(p.suffix != ".root" or not p.is_file() for p in paths):
        raise ValueError("provide completed production ROOT files")
    # Validate the reference before inventory. Same weights are frozen in each profile.
    profiles = {
        mode: truck_profile(reference, mode=mode) for mode in ("time_only", "gamma", "gamma_score")
    }
    # Filename order is not chronological across *_mod and restarted runs.
    import uproot

    from ibd_analysis.io.root_metadata import read_metadata

    starts = {}
    for path in paths:
        with uproot.open(path) as root:
            meta = read_metadata(root, sidecar_directory=metadata_directory or path.parent)
        starts[path] = meta["run_metadata"]["acquisition_start_unix_time"]
        if meta["run_metadata"].get("acquisition_status") != "completed":
            raise ValueError(f"acquisition is not complete: {path}")
    paths.sort(key=lambda p: (starts[p], str(p)))
    builder = ManifestBuilder(progress=progress)
    # Part IDs are unique within this snapshot; original filename/run/part remain
    # available in SourceFile. Source/pair identities use SHA+entry, not this index.
    manifest = builder.build(
        paths,
        dataset_label=label,
        sidecar_directory=metadata_directory or paths[0].parent,
        parts={str(p): i + 1 for i, p in enumerate(paths)},
    )
    for source in manifest.files:
        run = source.metadata["run_metadata"]
        if run.get("acquisition_status") != "completed":
            raise ValueError(f"acquisition is not complete: {source.input_fingerprint.path}")
    from ibd_analysis.contracts import validate_config_for_manifest

    for config in profiles.values():
        validate_config_for_manifest(config, manifest)
    output.mkdir(parents=True)
    atomic_json(output / "manifest.json", manifest.model_dump(mode="json"))
    atomic_json(output / "inventory.json", builder.report)
    for mode, config in profiles.items():
        atomic_json(output / f"{mode}.json", config.model_dump(mode="json"))
    atomic_json(
        output / "gamma_score_isolated.json",
        truck_profile(reference, isolated=True).model_dump(mode="json"),
    )
    atomic_json(output / "background.json", BackgroundConfig().model_dump(mode="json"))
    for mode in ("gamma", "gamma_score"):
        wide = profiles[mode].validated_replace(
            profile_name=profiles[mode].profile_name + "_wide", dt_max_ns=2_000_000
        )
        atomic_json(output / f"{mode}_wide.json", wide.model_dump(mode="json"))
    atomic_json(
        output / "background_wide.json",
        BackgroundConfig(shifts_ns=(5_000_000, 10_000_000, 20_000_000, 50_000_000)).model_dump(
            mode="json"
        ),
    )
    return dict(
        directory=str(output),
        files=len(paths),
        records=sum(s.entry_count for s in manifest.files),
        elapsed_observed_s=sum(s.elapsed_ns for s in manifest.segments) / 1e9,
        manifest_sha256=manifest.fingerprint(),
    )
