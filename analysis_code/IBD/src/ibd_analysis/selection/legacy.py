"""Opt-in 20260909 forward compatibility, isolated from recorded_peak_or defaults.

No off-time, reverse background, excess or legacy NPE conversion is computed here.
"""

import numpy as np

from ibd_analysis.contracts import ColumnBatch

from .inputs import SelectionInput, prepare_batch
from .profiles import legacy_inband_profile

POLICY = "legacy_forward_20260909"


def legacy_forward_profile():
    cfg = legacy_inband_profile()
    return cfg.validated_replace(
        profile_name=POLICY,
        # Integer ns encoding of old since_tag > 200000 (not >= 200000).
        veto=cfg.veto.validated_replace(post_ns=200_001),
        # Old isolated annotation includes exactly +200000 ns, so extra=0
        # corresponds to strict neighbor distances >200000 on either side.
        multiplicity=cfg.multiplicity.validated_replace(after_delayed_ns=200_001),
        notes=(
            "20260909 forward compatibility: strict post200us; prompt +/-11ms; "
            "legacy baseline/peak QA; raw isolated is an annotation, not a filter.",
        ),
    )


def prepare_legacy_forward(batch, builder, *, source=None, scalar_dependency_hash=None):
    cfg = legacy_forward_profile()
    prepared = prepare_batch(
        batch, cfg, builder, source=source, scalar_dependency_hash=scalar_dependency_hash
    )
    a = prepared.features.columns
    peak_min = 2 * builder.acquisition.baseline_samples + 20
    extra_quality = (
        (a["PulseStart_T0_CH0"] >= peak_min)
        & (a["PulseStart_T0_CH1"] >= peak_min)
        & (a["PulseStart_T0_CH0"] <= 2020)
        & (a["PulseStart_T0_CH1"] <= 2020)
        & (np.abs(a["asymmetry"]) < 1)
    )
    main = prepared.main_pass & extra_quality
    columns = dict(a)
    columns["energy_status"] = np.where(main, a["energy_status"], 1).astype(np.uint8)
    features = ColumnBatch(batch.segment, batch.entry_start, batch.entry_stop, columns)
    provenance = prepared.provenance | {"selection_policy": POLICY}
    return SelectionInput(features, main, prepared.calibration_pass, provenance)
