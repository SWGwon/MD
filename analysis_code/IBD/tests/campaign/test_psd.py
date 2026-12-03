import numpy as np
import pytest
import uproot

from ibd_analysis.campaign.models import Campaign
from ibd_analysis.campaign.psd import PsdSettings, export_studies, pulse_integrals, studies, study
from ibd_analysis.campaign.service import import_run
from ibd_analysis.contracts import DatasetManifest

from .test_campaign import project_for, register


def waveform():
    samples = np.full(1030, 8000, dtype=np.uint16)
    samples[200:220] -= 100
    samples[220:270] -= 10
    return samples


def test_independent_analytic_integrals():
    value = pulse_integrals(waveform(), PsdSettings())
    assert value["status"] == "valid"
    assert value["total_adc_sample"] == 2500
    assert value["tail_adc_sample"] == 500
    assert value["tail_fraction"] == 0.2
    rising = 16000 - waveform()
    assert pulse_integrals(rising, PsdSettings(polarity="rising"))["tail_fraction"] == 0.2


@pytest.mark.parametrize(
    "values,status",
    [
        (np.array([]), "missing_or_short_waveform"),
        (np.full(1030, np.nan), "nonfinite_waveform"),
        (np.zeros(1030), "adc_rail_or_out_of_range"),
        (np.full(1030, 20000), "adc_rail_or_out_of_range"),
        (np.full(1030, 8000), "below_height_or_snr"),
    ],
)
def test_bad_waveforms_are_explicit(values, status):
    assert pulse_integrals(values, PsdSettings())["status"] == status


def test_truncation_is_not_zero_tail():
    data = np.full(1030, 8000)
    data[-10:] -= 100
    assert pulse_integrals(data, PsdSettings())["status"] == "truncated_or_baseline_overlap"


@pytest.mark.parametrize(
    "updates",
    [
        {"tail_start_ns": 300},
        {"total_stop_ns": 301},
        {"total_start_ns": 2},
        {"max_records": 100001},
        {"entry_start": -1},
        {"baseline_samples": 1},
        {"sample_period_ns": 4},
    ],
)
def test_invalid_psd_settings(updates):
    with pytest.raises(ValueError):
        PsdSettings(**updates)


def wave_project(root_factory, tmp_path):
    path, arrays = root_factory(hardware={"trigger_polarity": "falling", "adc_bits": 14})
    samples = np.tile(waveform(), (6, 1))
    samples[2, 200] = 0
    arrays["ChannelMask"][1] = 1
    types = {k: v.dtype for k, v in arrays.items()}
    types.update(Waveform_CH0="1030 * uint16", Waveform_CH1="1030 * uint16")
    with uproot.update(path) as root:
        tree = root.mktree("phys_tree", types)
        tree.extend({**arrays, "Waveform_CH0": samples, "Waveform_CH1": samples})
    project = project_for([path], "source")
    manifest = DatasetManifest.model_validate(import_run(project, "r1"))
    return register(project, manifest, tmp_path)


def test_root_waveform_study_preserves_entry_ids_mask_and_scope(root_factory, tmp_path):
    project = wave_project(root_factory, tmp_path)
    result = study(project, "r1", PsdSettings(max_records=3))
    assert result["coverage"][0]["tree_cycle"] == 3
    assert len(result["rows"]) == 3
    assert result["counts"]["valid"] == 1
    assert result["rows"][0]["total_adc_sample"] == 5000
    assert result["rows"][0]["tail_fraction"] == 0.2
    assert result["rows"][1]["ch1"]["status"] == "unobserved"
    assert result["rows"][1]["tail_fraction"] is None
    assert result["rows"][2]["ch0"]["status"] == "adc_rail_or_out_of_range"
    subset = study(project, "r1", PsdSettings(entry_start=3, max_records=2))
    assert [r["entry_index"] for r in subset["rows"]] == [3, 4]
    assert result["rows"][0]["source_id"] != subset["rows"][0]["source_id"]
    directory = tmp_path / "psd-export"
    export_studies([result], directory)
    assert (directory / "psd.pdf").stat().st_size > 1000
    assert (directory / "r1.csv").read_text(encoding="utf-8-sig").count("event:v1:") == 3
    assert Campaign.from_json(project.to_json()) == project


def test_psd_rejects_missing_polairty_mismatch_and_duplicate_runs(root_factory, tmp_path):
    project = wave_project(root_factory, tmp_path)
    with pytest.raises(ValueError, match="polarity"):
        study(project, "r1", PsdSettings(polarity="rising"))
    with pytest.raises(ValueError, match="distinct"):
        studies(project, ["r1", "r1"], PsdSettings())
    with pytest.raises(ValueError, match="empty"):
        study(project, "r1", PsdSettings(entry_start=100))
