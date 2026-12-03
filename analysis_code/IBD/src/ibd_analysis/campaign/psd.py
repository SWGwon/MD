"""Bounded waveform diagnostics, deliberately separate from IBD selection.

No source pulse is assigned a neutron truth label. These are uncalibrated charge
and tail fractions, not a fitted classifier or a measurement of IBD efficiency.
"""

from collections import Counter
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import uproot
from pydantic import Field, model_validator

from ibd_analysis.contracts import SourceEventRef
from ibd_analysis.contracts.base import ContractModel, NonNegativeInt, Positive, PositiveInt
from ibd_analysis.io.cache import sha256_file, stat_signature

from .models import Campaign
from .service import checked_manifest, write_new_json


class PsdSettings(ContractModel):
    format: Literal["ibd-waveform-psd-1"] = "ibd-waveform-psd-1"
    sample_period_ns: Literal[2] = 2
    polarity: Literal["falling", "rising"] = "falling"
    adc_bits: Literal[14] = 14
    baseline_samples: PositiveInt = 100
    total_start_ns: int = -20
    total_stop_ns: PositiveInt = 300
    tail_start_ns: NonNegativeInt = 40
    minimum_height_adc: Positive = 10
    minimum_snr: Positive = 5
    entry_start: NonNegativeInt = 0
    max_records: Annotated[int, Field(strict=True, gt=0, le=100000)] = 5000

    @model_validator(mode="after")
    def gates(self):
        if (
            type(self.total_start_ns) is not int
            or self.total_start_ns > 0
            or self.tail_start_ns >= self.total_stop_ns
            or self.baseline_samples < 2
        ):
            raise ValueError("invalid baseline or total/tail integration gates")
        if any(
            x % self.sample_period_ns
            for x in (self.total_start_ns, self.total_stop_ns, self.tail_start_ns)
        ):
            raise ValueError("gate boundaries must be aligned to 2 ns samples")
        return self


def pulse_integrals(samples, settings):
    settings = PsdSettings.model_validate(settings)
    values = np.asarray(samples)
    if values.ndim != 1 or len(values) <= settings.baseline_samples:
        return {"status": "missing_or_short_waveform"}
    if not np.isfinite(values).all():
        return {"status": "nonfinite_waveform"}
    if np.any(values <= 0) or np.any(values >= 2**settings.adc_bits - 1):
        return {"status": "adc_rail_or_out_of_range"}
    baseline = values[: settings.baseline_samples].astype(float)
    pedestal = float(np.mean(baseline))
    rms = float(np.std(baseline))
    signal = values.astype(float) - pedestal
    if settings.polarity == "falling":
        signal = -signal
    peak = int(np.argmax(signal[settings.baseline_samples :])) + settings.baseline_samples
    height = float(signal[peak])
    if height < max(settings.minimum_height_adc, settings.minimum_snr * rms):
        return {"status": "below_height_or_snr", "baseline_rms_adc": rms}
    start = peak + settings.total_start_ns // settings.sample_period_ns
    stop = peak + settings.total_stop_ns // settings.sample_period_ns
    tail = peak + settings.tail_start_ns // settings.sample_period_ns
    if start < settings.baseline_samples or stop > len(values):
        return {"status": "truncated_or_baseline_overlap"}
    total_charge, tail_charge = float(np.sum(signal[start:stop])), float(np.sum(signal[tail:stop]))
    if total_charge <= 0:
        return {"status": "nonpositive_total_charge"}
    return {
        "status": "valid",
        "total_adc_sample": total_charge,
        "tail_adc_sample": tail_charge,
        "tail_fraction": tail_charge / total_charge,
        "baseline_adc": pedestal,
        "baseline_rms_adc": rms,
        "peak_sample": peak,
        "height_adc": height,
    }


def study(project, run_id, settings):
    project = Campaign.model_validate(project)
    settings = PsdSettings.model_validate(settings)
    manifest = checked_manifest(project, run_id)
    rows, coverage, counts = [], [], Counter()
    remaining, skip = settings.max_records, settings.entry_start
    for source in manifest.files:
        if skip >= source.entry_count:
            skip -= source.entry_count
            continue
        if not remaining:
            break
        path = source.input_fingerprint.path
        before = stat_signature(path)
        if sha256_file(path) != source.input_fingerprint.sha256 or stat_signature(path) != before:
            raise ValueError("source changed since manifest registration")
        hardware = source.metadata["run_metadata"]["hardware"]
        # Never silently reverse polarity or reinterpret an ADC changed in the field.
        if hardware.get("trigger_polarity") != settings.polarity:
            raise ValueError("PSD polarity differs from recorded acquisition")
        if hardware.get("adc_bits") != settings.adc_bits:
            raise ValueError("PSD ADC bits differ from recorded acquisition")
        start, stop = skip, min(source.entry_count, skip + remaining)
        with uproot.open(path, array_cache=None, object_cache=None) as root:
            tree = root[f"{source.tree_name};{source.tree_cycle}"]
            branches = ["ChannelMask", "Waveform_CH0", "Waveform_CH1"]
            if any(name not in tree for name in branches):
                raise ValueError(
                    "ROOT main waveforms unavailable; RAW-only adapter is not yet supported"
                )
            entry = start
            for batch in tree.iterate(
                branches, entry_start=start, entry_stop=stop, step_size=256, library="ak"
            ):
                for record in batch:
                    channels = []
                    for ch in (0, 1):
                        channels.append(
                            pulse_integrals(np.asarray(record[f"Waveform_CH{ch}"]), settings)
                            if int(record["ChannelMask"]) & (1 << ch)
                            else {"status": "unobserved"}
                        )
                    row = {
                        "source_id": SourceEventRef.create(
                            source.input_fingerprint.sha256, source.tree_cycle, entry
                        ).source_id,
                        "part": source.part,
                        "entry_index": entry,
                        "ch0": channels[0],
                        "ch1": channels[1],
                        "status": "valid"
                        if all(c["status"] == "valid" for c in channels)
                        else "invalid_main_pair",
                        "total_adc_sample": None,
                        "tail_fraction": None,
                    }
                    for ch, c in enumerate(channels):
                        counts[f"ch{ch}:{c['status']}"] += 1
                    if row["status"] == "valid":
                        total = sum(c["total_adc_sample"] for c in channels)
                        row.update(
                            total_adc_sample=total,
                            tail_fraction=sum(c["tail_adc_sample"] for c in channels) / total,
                        )
                    counts[row["status"]] += 1
                    rows.append(row)
                    entry += 1
        if stat_signature(path) != before:
            raise ValueError("source changed during waveform reading")
        coverage.append(
            {
                "file_id": source.file_id,
                "path": path,
                "entry_start": start,
                "entry_stop": stop,
                "tree_cycle": source.tree_cycle,
            }
        )
        remaining -= stop - start
        skip = 0
    if not rows:
        raise ValueError("requested waveform entry range is empty")
    return {
        "format": "ibd-waveform-study-1",
        "algorithm_sha256": sha256_file(__file__),
        "context": project.context(run_id).model_dump(mode="json"),
        "manifest_sha256": manifest.fingerprint(),
        "settings": settings.model_dump(mode="json"),
        "settings_sha256": settings.fingerprint(),
        "coverage": coverage,
        "counts": dict(counts),
        "rows": rows,
        "notice": "지정한 연속 entry 구간의 탐색용 PSD입니다. 전체 run의 입자 분율/선택 효율이 "
        "아닙니다. 선원에는 감마와 중성자가 섞입니다. pileup·입자 라벨·MeV 교정·"
        "PSD cut은 검증되지 않았고 IBD 선택에 적용하지 않습니다.",
    }


def studies(project, run_ids, settings):
    if not run_ids or len(run_ids) > 2 or len(set(run_ids)) != len(run_ids):
        raise ValueError("select one or two distinct runs")
    project = Campaign.model_validate(project)
    if len({project.context(r).detector.fingerprint() for r in run_ids}) != 1:
        raise ValueError("PSD run overlay requires the same detector configuration")
    return [study(project, run_id, settings) for run_id in run_ids]


def draw_studies(figure, documents):
    figure.clear()
    ax = figure.add_subplot(121)
    hist = figure.add_subplot(122)
    fractions = [r["tail_fraction"] for d in documents for r in d["rows"] if r["status"] == "valid"]
    edges = np.histogram_bin_edges(fractions, bins=50) if fractions else np.linspace(0, 1, 51)
    for doc in documents:
        rows = [r for r in doc["rows"] if r["status"] == "valid"]
        name = doc["context"]["run_id"]
        ax.scatter(
            [r["total_adc_sample"] for r in rows],
            [r["tail_fraction"] for r in rows],
            s=4,
            alpha=0.35,
            label=name,
        )
        hist.hist([r["tail_fraction"] for r in rows], bins=edges, histtype="step", label=name)
    ax.set(
        xlabel="Q_total (ch0 + ch1) [ADC sample]",
        ylabel="Q_tail / Q_total",
        title="Waveform PSD — selected entries",
    )
    hist.set(
        xlabel="Q_tail / Q_total", ylabel="Selected records", title="Unnormalised sample counts"
    )
    if documents:
        ax.legend(fontsize=8)
        hist.legend(fontsize=8)
    figure.tight_layout()


def export_studies(documents, directory):
    import csv

    from matplotlib.figure import Figure

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    for doc in documents:
        name = doc["context"]["run_id"]
        write_new_json(directory / f"{name}.json", doc)
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            fields = [
                "source_id",
                "part",
                "entry_index",
                "status",
                "total_adc_sample",
                "tail_fraction",
            ]
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(doc["rows"])
    figure = Figure(figsize=(12, 5))
    draw_studies(figure, documents)
    figure.savefig(directory / "psd.png", dpi=150)
    figure.savefig(directory / "psd.pdf")
    return str(directory.resolve())
