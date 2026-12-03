"""S02-only helpers; the shared S00 fixtures are read-only."""

import json
from pathlib import Path

import numpy as np
import pytest

from ibd_analysis.contracts import AnalysisConfig, ColumnBatch, DatasetManifest, SourceRecord
from ibd_analysis.features import AcquisitionSettings, FeatureBuilder
from ibd_analysis.features.core import record_columns

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/s00"


@pytest.fixture
def config():
    return AnalysisConfig.read_json(FIXTURE / "config.json")


@pytest.fixture
def manifest():
    return DatasetManifest.read_json(FIXTURE / "manifest.json")


@pytest.fixture
def records():
    return [
        SourceRecord.model_validate(
            {k: v for k, v in row.items() if k in SourceRecord.model_fields}
        )
        for row in json.loads((FIXTURE / "events.json").read_text())
    ]


@pytest.fixture
def acquisition():
    return AcquisitionSettings(
        polarity=("falling",) * 4,
        adc_bits=14,
        input_range_mvpp=2000,
        baseline_samples=411,
        evidence="synthetic acquisition",
    )


@pytest.fixture
def builder(acquisition):
    return FeatureBuilder(acquisition)


@pytest.fixture
def batch(records, manifest):
    group = [r for r in records if r.segment_id == manifest.segments[0].segment_id]
    return ColumnBatch(
        manifest.segments[0],
        0,
        len(group),
        {
            key: np.concatenate([record_columns(r)[key] for r in group])
            for key in record_columns(group[0])
        },
    )


def changed(batch, **changes):
    columns = {key: value.copy() for key, value in batch.columns.items()}
    for key, values in changes.items():
        for row, value in values.items():
            columns[key][row] = value
    return ColumnBatch(batch.segment, batch.entry_start, batch.entry_stop, columns)
