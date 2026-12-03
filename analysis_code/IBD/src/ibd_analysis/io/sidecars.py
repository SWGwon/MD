"""Locate acquisition sidecars by recorded RAW identity, independently of ROOT names."""

import hashlib
import re
from pathlib import Path


def bound_sidecar(root_path, strings, directories):
    # Local metadata and user-supplied folders come first. Original RAW locators
    # remain useful if production ROOTs were copied/renamed to another directory.
    root_path = Path(root_path)
    explicit = [directories] if isinstance(directories, (str, Path)) else list(directories)
    folders = [Path(p) for p in explicit if p] + [root_path.parent]
    names = [root_path.stem.removesuffix("_prod") + ".dat"]
    for key in ("ResolvedRawInputPath", "InputFile"):
        value = strings.get(key)
        if value:
            path = Path(value)
            names.append(path.name)
            if path.is_absolute():
                folders.append(path.parent)
    candidates = list(
        dict.fromkeys(folder / (name + ".run.json") for folder in folders for name in names)
    )
    # Fallback also handles a renamed sidecar or a stale same-name candidate.
    # Only the explicit/local folders are searched, never an entire RAW disk.
    candidates.extend(
        p for folder in folders[: len(explicit) + 1] for p in sorted(folder.glob("*.dat.run.json"))
    )
    from .root_metadata import strict_json

    binding = strict_json(strings.get("BasicConversion", "{}"))
    raw_sha = binding.get("raw_sha256_at_conversion")
    raw_size = binding.get("raw_size_bytes")
    if not isinstance(raw_sha, str) or not re.fullmatch(r"[0-9a-f]{64}", raw_sha):
        raise ValueError("BasicConversion requires a raw SHA256 for metadata binding")
    if type(raw_size) is not int or raw_size <= 0:
        raise ValueError("BasicConversion requires positive raw_size_bytes for metadata binding")
    errors = []
    for side in dict.fromkeys(candidates):
        if not side.is_file():
            continue
        try:
            raw = side.read_bytes()
            run = strict_json(raw.decode("utf-8"))
            if (
                raw_sha != run.get("raw_output_sha256")
                or type(run.get("raw_output_size_bytes")) is not int
                or raw_size != run.get("raw_output_size_bytes")
            ):
                raise ValueError("ROOT conversion and metadata refer to different raw data")
            conf = side.with_name(side.name.removesuffix(".run.json") + ".config.conf")
            config_raw = conf.read_bytes()
            if hashlib.sha256(config_raw).hexdigest() != run["config_sha256"]:
                raise ValueError("external acquisition config SHA256 mismatch")
            return run, dict(
                origin="raw_digest_bound_sidecar",
                metadata_path=str(side.resolve()),
                metadata_sha256=hashlib.sha256(raw).hexdigest(),
                metadata_snapshot=raw.decode("utf-8"),
                config_path=str(conf.resolve()),
                config_snapshot=config_raw.decode("utf-8"),
                config_sha256=hashlib.sha256(config_raw).hexdigest(),
                binding=binding,
            )
        except (OSError, KeyError, ValueError) as error:
            errors.append(f"{side.name}: {error}")
    if errors:
        raise ValueError("; ".join(errors[:3]))
    raise ValueError(
        "측정 메타데이터를 찾지 못했습니다. .dat.run.json과 .dat.config.conf가 있는 "
        "폴더를 「메타데이터 폴더」에 지정하세요."
    )
