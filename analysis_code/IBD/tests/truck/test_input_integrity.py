import hashlib
import json

import pytest

from ibd_analysis.io.manifest import ManifestBuilder, ManifestBuildError
from tests.s01.conftest import root_factory  # noqa: F401


def test_external_metadata_is_bound_to_raw_digest_and_config(tmp_path, root_factory):  # noqa: F811
    digest = "a" * 64
    path, _ = root_factory(
        strings={
            "RunMetadata": None,
            "RunMetadataSha256": None,
            "RunConfigExact": None,
            "RunConfigSha256": None,
            "BasicConversion": json.dumps(
                dict(raw_sha256_at_conversion=digest, raw_size_bytes=100)
            ),
        }
    )
    from ibd_analysis.io.root_metadata import EXPECTED_METADATA

    config = b"[explicit test]\n"
    run = dict(
        run_number=1,
        recorded_events=6,
        hardware={key: value for key, value in EXPECTED_METADATA.values()},
        raw_output_sha256=digest,
        raw_output_size_bytes=100,
        config_sha256=hashlib.sha256(config).hexdigest(),
    )
    stem = path.name.removesuffix("_prod.root")
    meta = tmp_path / (stem + ".dat.run.json")
    conf = tmp_path / (stem + ".dat.config.conf")
    meta.write_text(json.dumps(run))
    conf.write_bytes(config)
    builder = ManifestBuilder()
    manifest = builder.build([path], sidecar_directory=tmp_path)
    evidence = manifest.files[0].metadata["external_metadata"]
    assert evidence["metadata_sha256"] == hashlib.sha256(meta.read_bytes()).hexdigest()
    assert "RunMetadata" not in manifest.files[0].metadata["strings"]
    conf.write_bytes(config + b"changed")
    with pytest.raises(ManifestBuildError):
        builder.build([path], sidecar_directory=tmp_path)
    assert "config SHA256 mismatch" in str(builder.report["errors"])
    conf.write_bytes(config)
    run["raw_output_sha256"] = "b" * 64
    meta.write_text(json.dumps(run))
    with pytest.raises(ManifestBuildError):
        builder.build([path], sidecar_directory=tmp_path)
    assert "different raw data" in str(builder.report["errors"])
