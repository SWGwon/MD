import numpy as np

from ibd_analysis.background.artifacts import prepared_columns
from ibd_analysis.contracts import EnergyWindow
from tests.s03.support import batch, config, prepare


def setup(times, energies=None, tags=(), unknown=(), good=None, isolated=False, **changes):
    raw = batch(times, first_ttt=0, good=good, unknown=unknown)
    cfg = config()
    cfg = cfg.validated_replace(
        prompt=EnergyWindow(low=1000, high=2000),
        delayed=EnergyWindow(low=3000, high=4000),
        veto=cfg.veto.validated_replace(pre_ns=0, post_ns=0),
        multiplicity=cfg.multiplicity.validated_replace(
            max_extra_events=0 if isolated else 2**50,
            shared_event_policy="reject" if isolated else "allow",
            before_prompt_ns=16,
            after_delayed_ns=16,
        ),
        final_selection="isolated" if isolated else "all_pairs",
        **changes,
    )
    a = prepared_columns(prepare(raw, cfg))
    a = {k: v.copy() for k, v in a.items()}
    if energies is not None:
        a["energy_value"][:] = energies
        a["qsum_adc_sample"][:] = energies
    a["signal_ch2"][list(tags)] = 1
    return a, raw.segment, cfg


def poisson(seed, seconds=200.0, rate_p=100.0, rate_d=100.0, injected=0):
    rng = np.random.default_rng(seed)
    tp = rng.uniform(0, seconds, rng.poisson(rate_p * seconds))
    td = rng.uniform(0, seconds, rng.poisson(rate_d * seconds))
    inject = rng.uniform(0.1, seconds - 0.1, injected)
    t = np.r_[0.0, tp, td, inject, inject + 0.00004, seconds]
    q = np.r_[
        0.0,
        np.full(len(tp), 1500.0),
        np.full(len(td), 3500.0),
        np.full(injected, 1500.0),
        np.full(injected, 3500.0),
        0.0,
    ]
    order = np.argsort(t, kind="stable")
    times = (t[order] * 1e9 // 8 * 8).astype(np.int64)
    a, seg, cfg = setup(times, q[order], dt_min_ns=5000, dt_max_ns=200000)
    return a, seg, cfg
