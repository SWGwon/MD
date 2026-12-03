"""Measure streaming search at increasing K against exact clique pair counts."""

import json
import resource
import time
from pathlib import Path

import numpy as np

from ibd_analysis.selection import SelectionStage
from tests.s03.support import batch, config, prepare

results = []
for n in (128, 256, 512, 1024):
    raw = batch(np.r_[0, 1_000_000 + np.arange(n) * 8, 10_000_000])
    cfg = config(dt_min_ns=0, dt_max_ns=100_000, final_selection="all_pairs")
    cfg = cfg.validated_replace(
        multiplicity=cfg.multiplicity.validated_replace(
            before_prompt_ns=0,
            after_delayed_ns=0,
            shared_event_policy="allow",
            max_extra_events=2**63 - 1,
        ),
        veto=cfg.veto.validated_replace(pre_ns=0, post_ns=0),
    )
    prepared = prepare(raw, cfg)
    stage = SelectionStage(raw.segment, cfg, prepared.provenance)
    start = time.monotonic()
    stage.feed(prepared)
    count = max_block = 0
    for block in stage.drain():
        count += len(block)
        max_block = max(max_block, len(block))
    stage.require_complete()
    assert count == n * (n - 1) // 2 == stage.accepted_count
    results.append(
        dict(
            dense_records=n,
            expected_pairs=n * (n - 1) // 2,
            actual_pairs=count,
            seconds=time.monotonic() - start,
            max_output_block_pairs=max_block,
            max_buffer_records=stage.max_buffer_records,
            peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        )
    )
Path("docs/handoff/S03_density.json").write_text(
    json.dumps(
        {
            "scope": (
                "Selector and compact streaming blocks; "
                "excludes per-row JSON/Pydantic/Parquet output cost"
            ),
            "command": ".venv/bin/python -m tests.s03.benchmark_density",
            "runs": results,
        },
        indent=2,
    )
    + "\n"
)
print(json.dumps(results, indent=2))
