"""New datasets are explicit selections, independent of filenames and past profiles."""

import hashlib
import json
from pathlib import Path

import pytest

from ibd_analysis.io.sidecars import bound_sidecar
from ibd_analysis.jobs import datasets, truck
from ibd_analysis.jobs.datasets import (
    discover,
    inspect_input,
    prepare_analysis,
    profile_for_request,
)
from tests.s06.conftest import root_factory, spec  # noqa: F401


def test_discovery_nested_case_spaces_and_overlapping_inputs(tmp_path):
    nested = tmp_path / "new parking" / "arbitrary"
    nested.mkdir(parents=True)
    one = tmp_path / "first.root"
    two = nested / "다른 이름.ROOT"
    for path in (one, two, nested / "ignore.dat"):
        path.touch()
    assert discover([tmp_path, two, tmp_path / "*.root"]) == sorted([one, two])
    assert discover([tmp_path], recursive=False) == [one]
    with pytest.raises(ValueError, match="ROOT 파일이 없습니다"):
        discover([tmp_path / "new parking"], recursive=False)
    with pytest.raises(ValueError, match="경로를 찾을 수"):
        discover([tmp_path / "absent"])


def test_profile_is_independent_of_bundled_reference_and_previous_config(monkeypatch, tmp_path):
    monkeypatch.setattr(truck, "REFERENCE", tmp_path / "nonexistent.json")
    config = profile_for_request({})
    assert config.waveform is not None and config.psd is None and not config.psd_enabled
    assert config.waveform.charge_observable == "geometric_mean"
    changed = profile_for_request(dict(cuts=dict(prompt_low=1234, dt_max_ns=2_000_000)))
    assert changed.prompt.low == 1234 and changed.dt_max_ns == 2_000_000
    assert profile_for_request({}).prompt.low == 2000
    with pytest.raises(OSError):
        profile_for_request(dict(profile_mode="gamma"))
    with pytest.raises(ValueError):
        profile_for_request(dict(cuts=dict(prompt_low=60000)))


def test_source_selection_and_saved_profile_are_explicit(tmp_path):
    gamma = profile_for_request(dict(profile_mode="gamma"))
    score = profile_for_request(dict(profile_mode="gamma_score"))
    assert gamma.psd.delayed_role == "gamma" and score.psd.delayed_role == "gamma_score"
    reference = tmp_path / "reference.json"
    reference.write_text(score.psd.model_dump_json())
    custom = profile_for_request(dict(profile_mode="custom_reference", reference_path=reference))
    assert custom.psd == score.psd
    profile = tmp_path / "profile.json"
    profile.write_text(gamma.model_dump_json())
    assert profile_for_request(dict(profile_mode="profile", profile_path=profile)) == gamma


def write_sidecars(directory, name, digest="a" * 64):
    directory.mkdir(parents=True, exist_ok=True)
    config = b"settings\n"
    run = dict(
        raw_output_sha256=digest,
        raw_output_size_bytes=321,
        config_sha256=hashlib.sha256(config).hexdigest(),
    )
    sidecar = directory / (name + ".dat.run.json")
    sidecar.write_text(json.dumps(run))
    sidecar.with_name(name + ".dat.config.conf").write_bytes(config)
    return sidecar


def test_renamed_root_finds_recorded_raw_location_and_checks_binding(tmp_path):
    original = tmp_path / "original"
    sidecar = write_sidecars(original, "first")
    strings = dict(
        ResolvedRawInputPath=str(original / "first.dat"),
        BasicConversion=json.dumps(dict(raw_sha256_at_conversion="a" * 64, raw_size_bytes=321)),
    )
    _, evidence = bound_sidecar(tmp_path / "renamed.root", strings, [])
    assert evidence["metadata_path"] == str(sidecar)
    strings["BasicConversion"] = json.dumps(
        dict(raw_sha256_at_conversion="b" * 64, raw_size_bytes=321)
    )
    with pytest.raises(ValueError, match="different raw data"):
        bound_sidecar(tmp_path / "renamed.root", strings, [])


def test_explicit_metadata_directory_can_find_sha_bound_unrelated_name(tmp_path):
    sidecar = write_sidecars(tmp_path / "metadata", "different")
    binding = dict(
        BasicConversion=json.dumps(dict(raw_sha256_at_conversion="a" * 64, raw_size_bytes=321))
    )
    _, evidence = bound_sidecar(tmp_path / "any.root", binding, [sidecar.parent])
    assert evidence["metadata_path"] == str(sidecar)
    with pytest.raises(ValueError, match="메타데이터"):
        bound_sidecar(tmp_path / "any.root", binding, [])


def test_malformed_root_has_visible_reason(tmp_path):
    path = tmp_path / "broken.root"
    path.write_text("not a ROOT file")
    row = inspect_input(path)
    assert row["status"] == "unavailable" and row["reason"]
    assert row["signature"] is None


def test_prepare_freezes_selection_unique_parts_chronology_and_detects_change(
    spec,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    # Use the established scalar fixture for full manifest/RunSpec publication;
    # waveform-specific input inspection is exercised by the real ROOT GUI smoke.
    profile = tmp_path / "profile.json"
    profile.write_text(spec.config.model_dump_json())
    rows = [
        dict(
            path=f.input_fingerprint.path,
            name=Path(f.input_fingerprint.path).name,
            status="ready",
            signature={"size": f.entry_count},
            start_unix=i,
        )
        for i, f in enumerate(spec.manifest.files)
    ]
    monkeypatch.setattr(
        datasets, "inspect_input", lambda path, _: next(r for r in rows if r["path"] == path)
    )
    request = dict(
        selected=list(reversed(rows)),
        output_root=str(tmp_path / "output"),
        label="new data",
        profile_mode="profile",
        profile_path=str(profile),
    )
    value = prepare_analysis(request)
    assert [f["part"] for f in value["spec"]["manifest"]["files"]] == [1, 2]
    assert value["spec"]["manifest"]["files"][0]["input_fingerprint"]["path"] == rows[0]["path"]
    workspace = Path(value["workspace"])
    assert json.loads((workspace / "inputs/selection.json").read_text()) == request
    assert not Path(value["output"]).exists()
    assert prepare_analysis(request)["workspace"] != value["workspace"]
    request["selected"] = [dict(rows[0], signature={"size": -1})]
    with pytest.raises(ValueError, match="변경됐습니다"):
        prepare_analysis(request)


def test_long_time_window_uses_nonoverlapping_background(spec, tmp_path, monkeypatch):  # noqa: F811
    profile = tmp_path / "profile.json"
    profile.write_text(spec.config.validated_replace(dt_max_ns=2_000_000).model_dump_json())
    rows = [
        dict(path=f.input_fingerprint.path, name="x", status="ready", signature={}, start_unix=i)
        for i, f in enumerate(spec.manifest.files)
    ]
    monkeypatch.setattr(
        datasets, "inspect_input", lambda path, _: next(r for r in rows if r["path"] == path)
    )
    value = prepare_analysis(
        dict(
            selected=rows,
            output_root=str(tmp_path / "out"),
            profile_mode="profile",
            profile_path=str(profile),
        )
    )
    assert min(value["spec"]["background"]["shifts_ns"]) > 2_000_000


def test_stale_sidecar_name_does_not_hide_matching_raw_identity(tmp_path):
    write_sidecars(tmp_path, "renamed", digest="b" * 64)
    matching = write_sidecars(tmp_path, "other")
    binding = dict(
        BasicConversion=json.dumps(dict(raw_sha256_at_conversion="a" * 64, raw_size_bytes=321))
    )
    _, evidence = bound_sidecar(tmp_path / "renamed.root", binding, [])
    assert evidence["metadata_path"] == str(matching)
    with pytest.raises(ValueError, match="JSON object"):
        bound_sidecar(tmp_path / "renamed.root", dict(BasicConversion="[]"), [])


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"acquisition_status": "running"}, "수집 미완료"),
        ({"raw_output_finalized": False}, "저장이 아직"),
        ({"recorded_events": 5}, "기록 수"),
    ],
)
def test_unfinished_input_is_not_ready(root_factory, change, reason):  # noqa: F811
    path, _ = root_factory(run_changes=change)
    row = inspect_input(path)
    assert row["status"] == "unavailable" and reason in row["reason"]


def test_sidecar_binding_requires_both_digest_and_size(tmp_path):
    sidecar = write_sidecars(tmp_path, "original")
    run = json.loads(sidecar.read_text())
    del run["raw_output_size_bytes"]
    sidecar.write_text(json.dumps(run))
    with pytest.raises(ValueError, match="raw_size_bytes"):
        bound_sidecar(
            tmp_path / "original.root",
            dict(BasicConversion=json.dumps(dict(raw_sha256_at_conversion="a" * 64))),
            [],
        )
