"""S01-only synthetic ROOT producer; never writes shared fixtures or real data."""

import hashlib
import json

import numpy as np
import pytest
import uproot

from ibd_analysis.contracts import SCALAR_DTYPES
from ibd_analysis.io.root_metadata import EXPECTED_METADATA, ROOT_BRANCHES


@pytest.fixture
def root_factory(tmp_path):
    def make(
        part=1,
        *,
        ttt=None,
        overrides=None,
        hardware=None,
        strings=None,
        run_changes=None,
        omit=(),
        wrong_dtype=None,
        cycles=2,
    ):
        ttt = np.array([100, 102, 104, 106, 108, 110] if ttt is None else ttt, dtype=np.uint64)
        count = len(ttt)
        arrays = {
            name: np.full(count, 100.0, dtype=dtype)
            for name, dtype in SCALAR_DTYPES.items()
            if name in ROOT_BRANCHES
        }
        arrays.update(
            EventID=np.arange(count, dtype=np.uint32),
            SyncTime_TTT=ttt,
            BoardEventCounter=np.arange(count, dtype=np.uint32),
            ChannelMask=np.full(count, 15, dtype=np.uint16),
            RecordLength=np.full(count, 1030, dtype=np.uint32),
        )
        arrays.update(overrides or {})
        for name in omit:
            arrays.pop(name)
        for name, dtype in (wrong_dtype or {}).items():
            arrays[name] = arrays[name].astype(dtype)
        hw = {key: expected for key, expected in EXPECTED_METADATA.values()}
        hw.update(hardware or {})
        config = "[Synthetic S01]\npart-independent = true\n\n"
        run = {
            "run_number": 1,
            "recorded_events": count,
            "hardware": hw,
            "acquisition_start_unix_time": 1_700_000_000 + part * 1000,
            "acquisition_end_unix_time": 1_700_000_100 + part * 1000,
        }
        run.update(run_changes or {})
        raw_metadata = json.dumps(run, indent=2) + "\n"
        objects = {
            "RunMetadata": raw_metadata,
            "RunMetadataSha256": hashlib.sha256(raw_metadata.encode()).hexdigest(),
            "RunConfigExact": config,
            "RunConfigSha256": hashlib.sha256(config.encode()).hexdigest(),
            "ResolvedRawInputPath": str(tmp_path / f"missing_part{part}.dat"),
        }
        objects.update(strings or {})
        path = tmp_path / f"s01_run001_part{part:02d}_prod.root"
        with uproot.recreate(path) as root:
            for cycle in range(cycles):
                tree = root.mktree("phys_tree", {k: v.dtype for k, v in arrays.items()})
                tree.extend(
                    arrays if cycle == cycles - 1 else {k: v[:1] for k, v in arrays.items()}
                )
            for name, value in objects.items():
                if value is not None:
                    root[name] = value
        return path, arrays

    return make
