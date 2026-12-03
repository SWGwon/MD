"""Cut comparisons saved with each waveform selection, using the same evaluator."""

import numpy as np

from ibd_analysis.features.pulse import source_response

from .pairs import PairEvaluator


def pulse_diagnostics(records, segment, config, p, d):
    from ibd_analysis.background.core import finish_graph

    a = records
    charge = a["charge_adc_sample"]
    high = max(config.prompt.high, config.delayed.high)
    charge_edges = np.linspace(0, high, 81)
    dt_edges = np.linspace(config.dt_min_ns / 1000, config.dt_max_ns / 1000, 81)
    psd_edges = np.linspace(-0.1, 0.4, 81)
    out = dict(charge_edges=charge_edges, dt_edges_us=dt_edges, psd_edges=psd_edges)
    finite = np.isfinite(charge[p]) & np.isfinite(charge[d])

    def hist(name, selected):
        valid = selected & finite
        h = np.histogram2d(charge[p[valid]], charge[d[valid]], bins=(charge_edges,) * 2)[0]
        out[name + "_charge_2d"] = h.astype("i8")
        out[name + "_dt"] = np.histogram(
            (a["local_ns"][d[selected]] - a["local_ns"][p[selected]]) / 1000, dt_edges
        )[0]
        out[name + "_count"] = np.int64(selected.sum())
        out[name + "_outside_or_nonfinite"] = np.int64(selected.sum() - h.sum())

    hist("time_only", np.ones(len(p), bool))
    configs = {
        "quality_veto": config.validated_replace(psd=None, psd_enabled=False),
        "selected": config,
    }
    if config.psd is not None:
        configs["before_score"] = config.validated_replace(
            psd=config.psd.validated_replace(delayed_role="gamma")
        )
    for name, cfg in configs.items():
        view = dict(a)
        if cfg.psd is not None:
            _, view["prompt_psd_pass"], view["delayed_psd_pass"] = source_response(
                a["charge_adc_sample"], a["psd_mean"], cfg.psd
            )
        ev = PairEvaluator(view, segment, cfg)
        _, mask, _, _ = ev.evaluate_indices(p, d)
        # Rebuild sharing for each cut variant; do not inherit isolation from the final graph.
        mask, _ = finish_graph(mask, p, d, len(charge), cfg)
        hist(name, mask == 0)
    good = a["main_pass"] & np.isfinite(charge) & np.isfinite(a["psd_mean"])
    out["charge_psd_records"] = np.histogram2d(
        charge[good], a["psd_mean"][good], bins=(charge_edges, psd_edges)
    )[0].astype("i8")
    return out
