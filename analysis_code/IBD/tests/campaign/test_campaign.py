import json
from pathlib import Path

import pytest

from ibd_analysis.campaign.models import (
    CONTEXT_KEY,
    CalibrationBinding,
    Campaign,
    DetectorConfiguration,
    Position,
    Run,
    RunInput,
    manifest_context,
)
from ibd_analysis.campaign.service import (
    checked_manifest,
    comparison,
    export_comparison,
    import_run,
    save_campaign,
)
from ibd_analysis.cli import main
from ibd_analysis.contracts import (
    CalibrationRef,
    DatasetManifest,
    content_hash,
    validate_config_for_manifest,
)
from ibd_analysis.io.manifest import build_manifest
from ibd_analysis.jobs.pipeline import run_pipeline


def project_for(paths, role="commissioning"):
    return Campaign(
        campaign_id="field-upgrade",
        label="Synthetic field campaign",
        detectors=(
            DetectorConfiguration(configuration_id="new-liquid", label="Unknown new liquid"),
        ),
        positions=(
            Position(
                position_id="A",
                label="A",
                distance_m=10.0,
                distance_uncertainty_m=0.1,
                distance_reference="core to target centre",
            ),
        ),
        runs=(
            Run(
                run_id="r1",
                detector_configuration_id="new-liquid",
                position_id="A",
                role=role,
                source_name="Cf (isotope unspecified)" if role == "source" else None,
                source_position="centre" if role == "source" else None,
                inputs=tuple(RunInput(part=i, path=str(p)) for i, p in enumerate(paths, 1)),
            ),
        ),
    )


def attach_context(manifest, project):
    context = project.context("r1")
    return manifest.validated_replace(
        user_setup=context.detector.user_setup(),
        files=tuple(
            f.validated_replace(
                metadata={**f.metadata, CONTEXT_KEY: context.model_dump(mode="json")}
            )
            for f in manifest.files
        ),
    )


def register(project, manifest, tmp_path):
    path = tmp_path / "registered.json"
    path.write_text(manifest.to_json())
    return project.validated_replace(
        runs=(project.runs[0].validated_replace(manifest_path=str(path)),)
    )


def test_unknown_ingestion_and_explicit_arbitrary_filename(root_factory, tmp_path):
    path, _ = root_factory()
    original = build_manifest([path])
    assert original.user_setup.provenance == "unknown"
    assert original.user_setup.gd_concentration_percent is None
    assert original.user_setup.hdpe_mm is None
    moved = tmp_path / "AmBe_centre.root"
    path.rename(moved)
    project = project_for([moved], "source")
    manifest = DatasetManifest.model_validate(import_run(project, "r1"))
    assert manifest.files[0].part == 1
    assert manifest_context(manifest).role == "source"
    assert manifest.files[0].file_id == original.files[0].file_id
    assert manifest.segments == original.segments
    assert manifest.capabilities.psd.status == "unavailable"


def test_legacy_serialization_hashes_are_unchanged():
    from ibd_analysis.jobs.spec import RunSpec

    fixture = Path(__file__).parents[1] / "fixtures" / "s00" / "manifest.json"
    data = json.loads(fixture.read_text())
    manifest = DatasetManifest.model_validate(data)
    assert manifest_context(manifest) is None
    assert manifest.model_dump(mode="json") == data
    assert manifest.fingerprint() == content_hash(data)
    # Also check the actual prior release's saved run envelope when available.
    old_job = Path("/home/sgwon/MD/results/ibd/gui/S08/day4_export/job.json")
    if old_job.exists():
        data = json.loads(old_job.read_text())
        assert RunSpec.model_validate(data).model_dump(mode="json") == data


@pytest.mark.parametrize(
    "updates",
    [
        {"gd_percent": -1.0},
        {"din_percent": 101.0},
        {"gd_percent": float("nan")},
        {"gd_percent": "0.5"},
        {"fill_mass_kg": 0.0},
        {"configuration_id": "../escape"},
    ],
)
def test_detector_rejects_invalid_measurements(updates):
    with pytest.raises(ValueError):
        DetectorConfiguration.model_validate({"configuration_id": "new", "label": "New", **updates})


def test_explicit_zero_din_is_not_unknown():
    d = DetectorConfiguration(
        configuration_id="old", label="No DIN", din_percent=0.0, din_basis="volume"
    )
    assert d.din_percent == 0
    assert DetectorConfiguration(configuration_id="new", label="TBD").din_percent is None


@pytest.mark.parametrize(
    "updates",
    [
        {"role": "source"},
        {"role": "reactor_off", "reactor_power_mw": 1.0},
        {"role": "reactor_on", "reactor_power_mw": 0.0},
        {"started_at": "2026-09-15T12:00:00"},
        {"started_at": "2026-09-15T12:00:00+09:00", "ended_at": "2026-09-15T02:00:00+00:00"},
        {"source_name": "Cs"},
    ],
)
def test_run_role_and_timezone_checks(updates):
    with pytest.raises(ValueError):
        project_for(["file.root"]).runs[0].validated_replace(**updates)


def test_relative_paths_duplicate_protection_and_safe_save(tmp_path):
    project = project_for(["source.root"])
    save_campaign(project, tmp_path / "campaign.json")
    loaded = Campaign.load(tmp_path / "campaign.json")
    assert loaded.runs[0].inputs[0].path == str(tmp_path / "source.root")
    with pytest.raises(ValueError, match="multiple runs"):
        loaded.validated_replace(
            runs=loaded.runs + (loaded.runs[0].validated_replace(run_id="r2"),)
        )
    with pytest.raises(ValueError, match=".json"):
        save_campaign(project, tmp_path / "source.root")
    path = tmp_path / "protected.json"
    project = project.validated_replace(
        runs=(project.runs[0].validated_replace(manifest_path=str(path)),)
    )
    with pytest.raises(ValueError, match="overwrite"):
        save_campaign(project, path)


def test_context_rejects_mixing_and_changed_setup(spec):
    project = project_for([f.input_fingerprint.path for f in spec.manifest.files])
    manifest = attach_context(spec.manifest, project)
    files = list(manifest.files)
    ctx = project.context("r1").validated_replace(run_id="another-run")
    files[1] = files[1].validated_replace(
        metadata={**files[1].metadata, CONTEXT_KEY: ctx.model_dump(mode="json")}
    )
    with pytest.raises(ValueError, match="exactly one run"):
        manifest.validated_replace(files=tuple(files))
    files[1] = spec.manifest.files[1]
    with pytest.raises(ValueError, match="missing on some"):
        manifest.validated_replace(files=tuple(files))
    with pytest.raises(ValueError, match="installation differs"):
        manifest.validated_replace(
            user_setup=manifest.user_setup.validated_replace(gd_concentration_percent=0.1)
        )


def test_source_role_cannot_be_used_for_ibd_selection(spec):
    project = project_for([f.input_fingerprint.path for f in spec.manifest.files], "source")
    with pytest.raises(ValueError, match="source workspace"):
        spec.validated_replace(manifest=attach_context(spec.manifest, project))


def test_calibration_requires_detector_dsp_and_acquisition_binding(spec):
    project = project_for([f.input_fingerprint.path for f in spec.manifest.files])
    manifest = attach_context(spec.manifest, project)
    ref = CalibrationRef(
        calibration_id="nominal",
        artifact_path="unloaded.json",
        artifact_sha256="a" * 64,
        output_unit="nominal_NPE",
        status="nominal_assumption",
        valid_segment_ids=tuple(s.segment_id for s in manifest.segments),
        evidence="test",
    )
    config = spec.config.validated_replace(calibrations=(ref,))
    with pytest.raises(ValueError, match="not explicitly bound"):
        validate_config_for_manifest(config, manifest)
    binding = CalibrationBinding(
        artifact_sha256=ref.artifact_sha256,
        detector_configuration_sha256=project.detectors[0].fingerprint(),
        dsp_sha256=ref.dsp.fingerprint(),
        acquisition_config_sha256=(manifest.files[0].embedded_config_sha256,),
        evidence="Synthetic applicability check, not physics validation",
    )
    unbound_context = project.context("r1")
    project = project.validated_replace(calibration_bindings=(binding,))
    assert project.context("r1") == unbound_context  # an unused calibration changes no run
    project = project.validated_replace(
        runs=(project.runs[0].validated_replace(calibration_artifacts=(binding.artifact_sha256,)),)
    )
    bound = attach_context(spec.manifest, project)
    validate_config_for_manifest(config, bound)
    for bad in (
        binding.validated_replace(dsp_sha256="b" * 64),
        binding.validated_replace(acquisition_config_sha256=("b" * 64,)),
    ):
        bad_project = project.validated_replace(calibration_bindings=(bad,))
        with pytest.raises(ValueError, match="not explicitly bound"):
            validate_config_for_manifest(config, attach_context(spec.manifest, bad_project))
    with pytest.raises(ValueError, match="changed detector"):
        project.validated_replace(
            detectors=(project.detectors[0].validated_replace(din_percent=8.0),)
        )


def test_conditions_reach_pipeline_result_and_comparison(spec, tmp_path):
    from ibd_analysis.jobs.access import open_result
    from ibd_analysis.reporting import export_result

    project = project_for([f.input_fingerprint.path for f in spec.manifest.files], "reactor_on")
    manifest = attach_context(spec.manifest, project)
    project = register(project, manifest, tmp_path)
    changed = spec.validated_replace(manifest=manifest)
    assert changed.identity() != spec.identity()
    output = tmp_path / "result"
    assert run_pipeline(changed, output)["state"] == "complete"
    project = project.validated_replace(
        runs=(project.runs[0].validated_replace(result_path=str(output)),)
    )
    report = comparison(project)
    assert report["errors"] == []
    row = report["rows"][0]
    assert row["accepted_candidates"] == 4
    assert row["candidate_rate_per_day"] == pytest.approx(4 * 86400 / row["analysis_exposure_s"])
    assert row["daq_live_time_s"] is None
    assert row["data_kind"] == "synthetic"
    assert row["distance_m"] == 10.0
    assert manifest_context(
        DatasetManifest.model_validate(open_result(output)["manifest"])
    ) == project.context("r1")
    export_comparison(report, tmp_path / "comparison")
    with pytest.raises(ValueError, match="outside immutable"):
        export_comparison(report, output / "comparison")
    assert (tmp_path / "comparison" / "comparison.pdf").stat().st_size > 1000
    export_result(output, tmp_path / "export")
    assert "field-upgrade" in (tmp_path / "export" / "report.md").read_text()
    moved = project.validated_replace(
        positions=(project.positions[0].validated_replace(distance_m=12.0),)
    )
    with pytest.raises(ValueError, match="변경"):
        checked_manifest(moved, "r1")
    assert comparison(moved)["rows"] == []
    assert comparison(moved)["errors"]


def test_campaign_cli_creation_validation_and_import(root_factory, tmp_path, capsys):
    empty = tmp_path / "empty.json"
    assert main(["campaign-new", "--id", "test", "--label", "Test", "--output", str(empty)]) == 0
    assert main(["campaign-new", "--id", "test", "--label", "Test", "--output", str(empty)]) == 2
    path, _ = root_factory()
    project = project_for([path])
    project_path, manifest_path = tmp_path / "campaign.json", tmp_path / "manifest.json"
    save_campaign(project, project_path)
    assert main(["campaign-validate", str(project_path)]) == 0
    assert (
        main(["campaign-import", str(project_path), "--run", "r1", "--output", str(manifest_path)])
        == 0
    )
    assert Campaign.load(project_path).runs[0].manifest_path == str(manifest_path)
    assert (
        manifest_context(DatasetManifest.read_json(manifest_path)).campaign_id
        == project.campaign_id
    )
