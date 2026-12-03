"""Bounded waveform DSP shared by truck analysis and source validation."""

import numpy as np


def extract_pulses(waveforms):
    """Negative pulses; source-reference arithmetic, no waveform or event thinning."""
    w = np.asarray(waveforms)
    if w.ndim != 3 or w.shape[1] not in (2, 4) or w.shape[2] < 110:
        raise ValueError("expected records x (2 or 4) channels x samples, length >= 110")
    if w.dtype.kind not in "ui" or np.any(w > 16383):
        raise ValueError("waveforms must contain 14-bit unsigned ADC samples")
    peak = w.argmin(axis=2)
    baseline = w[:, :, :100].mean(axis=2)
    minimum = w.min(axis=2)
    height = baseline - minimum
    length = w.shape[2]

    def gate(post, pedestal):
        indices = peak[:, :, None] + np.arange(-10, post)
        inside = (indices >= 0) & (indices < length)
        samples = np.take_along_axis(w, np.clip(indices, 0, length - 1), axis=2)
        return ((pedestal[:, :, None] - samples) * inside).sum(axis=2).astype("f4")

    q60 = gate(20, baseline)
    q220 = gate(100, baseline)
    q40 = gate(10, baseline.astype("f4").astype("f8"))
    with np.errstate(divide="ignore", invalid="ignore"):
        psd = 1 - q40.astype("f8") / q220.astype("f8")
        charge = np.sqrt(
            np.maximum(q220[:, 0].astype("f8"), 0) * np.maximum(q220[:, 1].astype("f8"), 0)
        )
    return dict(
        peak=peak,
        baseline=baseline.astype("f4"),
        rms=w[:, :, :100].std(axis=2).astype("f4"),
        height=height.astype("f4"),
        minimum=minimum,
        q60=q60,
        q220=q220,
        q40=q40,
        psd=psd,
        charge=charge,
        psd_mean=psd[:, :2].mean(axis=1),
        gate_valid=(peak >= 110) & (peak + 100 <= length),
    )


def source_response(charge, psd, model):
    gamma = np.zeros(len(charge), dtype=bool)
    for band in model.gamma_bands:
        gamma |= (
            (charge >= band.charge_low)
            & (charge < band.charge_high)
            & (psd >= band.psd_low)
            & (psd <= band.psd_high)
        )
    score = np.full(len(charge), np.nan)
    if model.score is not None:
        grid = model.score
        qi = np.searchsorted(grid.charge_edges, charge, side="right") - 1
        pi = np.searchsorted(grid.psd_edges, psd, side="right") - 1
        valid = (
            np.isfinite(charge)
            & np.isfinite(psd)
            & (qi >= 0)
            & (qi < len(grid.charge_edges) - 1)
            & (pi >= 0)
            & (pi < len(grid.psd_edges) - 1)
        )
        score[valid] = np.asarray(grid.values)[qi[valid], pi[valid]]
    finite = np.isfinite(charge) & np.isfinite(psd)
    prompt = gamma if model.prompt_role == "gamma" else finite
    delayed = gamma.copy() if model.delayed_role != "any" else finite
    if model.delayed_role == "gamma_score":
        delayed &= np.isfinite(score) & (score >= model.score.threshold)
    return score, prompt, delayed


def waveform_columns(columns, waveforms, config):
    pulses = extract_pulses(waveforms)
    if waveforms.shape[1] != 4 or np.any(columns["RecordLength"] != waveforms.shape[2]):
        raise ValueError("field waveform shape does not match scalar RecordLength/channels")
    a = dict(columns)
    for ch in range(4):
        for branch, key in (
            ("Charge", "q220"),
            ("ShortCharge", "q40"),
            ("PulseHeight", "height"),
            ("Baseline", "baseline"),
        ):
            a[f"{branch}_CH{ch}"] = pulses[key][:, ch].astype("f8")
        a[f"PulseStart_T0_CH{ch}"] = pulses["peak"][:, ch].astype("f8") * 2
    extra = dict(charge_adc_sample=pulses["charge"], psd_mean=pulses["psd_mean"])
    for ch in (0, 1):
        for name, key in (
            ("charge220", "q220"),
            ("charge40", "q40"),
            ("psd", "psd"),
            ("baseline100", "baseline"),
            ("baseline_rms100", "rms"),
        ):
            extra[f"{name}_ch{ch}"] = pulses[key][:, ch].astype("f8")
    n = len(pulses["charge"])
    if config.psd is None:
        score, prompt, delayed = np.full(n, np.nan), np.ones(n, bool), np.ones(n, bool)
    else:
        score, prompt, delayed = source_response(pulses["charge"], pulses["psd_mean"], config.psd)
    extra.update(source_score=score, prompt_psd_pass=prompt, delayed_psd_pass=delayed)
    return a, extra, pulses
