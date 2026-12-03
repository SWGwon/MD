import numpy as np
import pytest

from ibd_analysis.background import analyze_segment
from ibd_analysis.contracts import AnalysisConfig, CutFlag
from ibd_analysis.contracts.pulse import PsdSelection, WaveformAnalysis
from ibd_analysis.features.pulse import extract_pulses, source_response
from ibd_analysis.jobs.truck import truck_profile
from ibd_analysis.selection.pairs import PairEvaluator
from tests.s04.support import setup
from tests.s04.test_controls import bg


def test_gate_integrals_have_independent_analytic_answer():
    w = np.full((1, 2, 256), 1000, dtype=np.uint16)
    for ch, scale in enumerate((1, 2)):
        w[0, ch, 120] -= 100 * scale
        w[0, ch, 121:140] -= 10 * scale
        w[0, ch, 140:220] -= scale
    a = extract_pulses(w)
    np.testing.assert_array_equal(a["q60"], [[290, 580]])
    np.testing.assert_array_equal(a["q220"], [[370, 740]])
    np.testing.assert_array_equal(a["q40"], [[190, 380]])
    assert a["charge"][0] == pytest.approx(np.sqrt(370 * 740))
    assert a["psd_mean"][0] == pytest.approx(180 / 370)
    assert a["gate_valid"].all()
    assert a["charge"][0] != a["q220"].sum()
    # Early waveform pulse is rejected even if its charge can be integrated.
    early = np.roll(w, -20, axis=2)
    assert not extract_pulses(early)["gate_valid"].any()


def test_source_boundaries_and_unknown_bins_fail_closed():
    model = PsdSelection(
        gamma_bands=[dict(charge_low=2000, charge_high=50000, psd_low=0.1, psd_high=0.2)],
        delayed_role="gamma_score",
        score=dict(
            charge_edges=[2000, 10000, 50000],
            psd_edges=[0.1, 0.2],
            values=[[0.5], [2.0]],
            threshold=1.0,
        ),
        references=[dict(name="synthetic", sha256="0" * 64, description="test only")],
        training="synthetic analytic grid",
        applicability="test only",
    )
    q = np.array([1999, 2000, 9999, 10000, 50000, 20000, np.nan])
    psd = np.array([0.15, 0.1, 0.15, 0.15, 0.15, np.nan, 0.15])
    _, prompt, delayed = source_response(q, psd, model)
    assert prompt.tolist() == [False, True, True, True, False, False, False]
    assert delayed.tolist() == [False, False, False, True, False, False, False]
    # Source band includes its upper PSD boundary; score grid has half-open bins.
    _, p, d = source_response(np.array([10000.0]), np.array([0.2]), model)
    assert p[0] and not d[0]


def test_scalar_alias_cannot_enable_psd_or_reuse_sum_calibration():
    cfg = truck_profile()
    with pytest.raises(ValueError, match="DSP must match"):
        cfg.validated_replace(waveform=None)
    with pytest.raises(ValueError, match="explicit source PSD"):
        cfg.validated_replace(psd=None)
    with pytest.raises(ValueError, match="no validated energy calibration"):
        cfg.validated_replace(
            prompt=cfg.prompt.validated_replace(unit="calibrated_MeV"),
            delayed=cfg.delayed.validated_replace(unit="calibrated_MeV"),
        )
    d = cfg.model_dump(mode="json")
    d["psd"]["score"]["values"][0][0] += 0.1
    assert AnalysisConfig.model_validate(d).fingerprint() != cfg.fingerprint()


def test_psd_is_retained_in_shift_and_muon_controls_and_roles_reverse():
    a, segment, cfg = setup(
        [0, 3160, 3200, 3560, 3600, 3960, 4000, 16000, 32000],
        [0, 1500, 3500, 1500, 3500, 1500, 3500, 0, 0],
    )
    model = truck_profile().psd
    cfg = cfg.validated_replace(waveform=WaveformAnalysis(), psd=model, psd_enabled=True)
    a["prompt_psd_pass"] = np.ones(len(a["local_ns"]), bool)
    a["delayed_psd_pass"] = np.zeros(len(a["local_ns"]), bool)
    result = analyze_segment(a, segment, cfg, bg())
    # All delayed roles fail independently of whether the control removes veto bits.
    for name, table in result.tables.items():
        assert not table["accepted"].any(), name
        assert np.all(table["base_failed_mask"] & int(CutFlag.DELAYED_PSD)), name
    a["delayed_psd_pass"][2] = True
    result = analyze_segment(a, segment, cfg, bg())
    assert result.summary["controls"]["forward"]["count"] == 1
    del a["delayed_psd_pass"]
    a["tag"] = np.zeros(len(a["local_ns"]), dtype=np.uint8)
    with pytest.raises(KeyError):
        PairEvaluator(a, segment, cfg)
