import numpy as np
import pytest

from ibd_analysis.contracts import SourceEventRef
from ibd_analysis.io.legacy import artifact_for
from ibd_analysis.io.raw import WaveformProvider
from ibd_analysis.io.root import RootReader
from ibd_analysis.jobs.access import WaveformBinding, WaveformLinks, pair_details
from ibd_analysis.jobs.pipeline import run_pipeline
from ibd_analysis.jobs.rows import CandidateStore
from ibd_analysis.jobs.spec import make_builder


def waveform():
    w = np.full((4, 1030), 1000, dtype=np.uint16)
    w[:2, 490:520] = 801
    w[:2, 500] = 800
    return w


def binding(spec, tmp_path):
    source = spec.manifest.files[0]
    ref = SourceEventRef.create(source.input_fingerprint.sha256, source.tree_cycle, 1)
    waves = np.stack([waveform(), waveform()])
    waves[1, 0, 900] = 1001  # different waveform, identical schema3 scalar features
    path = tmp_path / "two_distinct_entries.npz"
    np.savez_compressed(path, entry=np.array([1, 2]), waveform=waves)
    return source, ref, artifact_for(path, rows=2)


def test_cache_entry_mapping_must_match_even_when_scalars_identical(spec, tmp_path):
    source, ref, artifact = binding(spec, tmp_path)
    record = RootReader().read_source(spec.manifest, ref)
    provider = WaveformProvider(
        lambda sid: record, (source,), make_builder(spec, source).acquisition
    )
    provider.register_cache(
        artifact, (record,), entries=[1], historical_source_sha256=ref.file_sha256
    )
    lookup = provider.locate(ref.source_id)
    assert lookup.status == "mismatch", "cache row 1 declares source entry 2, not requested entry 1"
    assert "entry" in lookup.reason.lower()


@pytest.mark.parametrize("damage", ("changed", "deleted"))
def test_saved_waveform_binding_checksum_on_cold_detail(spec, tmp_path, damage):
    _, ref, artifact = binding(spec, tmp_path)
    links = WaveformLinks(caches=(WaveformBinding(source=ref, artifact=artifact, row=0),))
    path = tmp_path / "bindings.json"
    path.write_text(links.to_json())
    job = spec.validated_replace(waveform_links=artifact_for(path))
    out = tmp_path / "result"
    run_pipeline(job, out)
    pair = CandidateStore(out / "candidates.sqlite", 4).get_rows(0, 1)[0]
    assert pair_details(out, pair.pair_id)[0]["lookup"]["status"] == "available"
    saved = out / "waveform_links.json"
    if damage == "changed":
        saved.write_text(WaveformLinks().to_json())
    else:
        saved.unlink()
    with pytest.raises((ValueError, OSError)):
        pair_details(out, pair.pair_id)
