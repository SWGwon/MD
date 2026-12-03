"""Vectorized schema3 features. Every source row survives, including invalid main events."""

import numpy as np

from ibd_analysis.contracts import (
    ChannelScalars,
    ChannelSignal,
    ColumnBatch,
    EventFeatures,
    MeasuredEnergy,
    QualityFlag,
    SourceEventRef,
    SourceRecord,
)
from ibd_analysis.contracts.api import ENERGY_STATUS_CODES, SCALAR_DTYPES, SIGNAL_CODES

from .calibration import CalibrationStore
from .provenance import dependency_snapshot, feature_config_hash
from .settings import AcquisitionSettings, FeatureSettings

BRANCH_FIELDS = {
    "Charge": "charge_adc_sample",
    "ShortCharge": "short_charge_adc_sample",
    "PulseHeight": "height_adc",
    "Baseline": "baseline_adc",
    "PulseStart_T0": "peak_time_ns",
}


def finite_or_none(value):
    return float(value) if np.isfinite(value) else None


class FeatureBuilder:
    def __init__(
        self,
        acquisition: AcquisitionSettings,
        *,
        settings=None,
        calibrations=None,
        legacy_signals=None,
        waveform_loader=None,
    ):
        self.waveform_loader = waveform_loader
        self.acquisition = acquisition
        self.settings = settings or FeatureSettings()
        self.calibrations = calibrations or CalibrationStore()
        self.legacy_signals = legacy_signals

    def dependency_snapshot(self, batch, config, *, scalar_dependency_hash):
        return dependency_snapshot(
            batch,
            config,
            self.settings,
            self.acquisition,
            scalar_dependency_hash=scalar_dependency_hash,
            legacy_dependency_hash=self.legacy_signals.dependency_hash
            if self.legacy_signals is not None
            else None,
            gain_context_ids=self.calibrations.gain_context_ids,
        )

    def _calculate(self, columns, segment_id, config):
        if config.dsp != self.acquisition.dsp:
            raise ValueError("source and configured DSP definitions differ")
        if config.veto.mode == "recorded_pulse_or":
            raise ValueError("recorded_pulse_or requires a validated waveform pulse algorithm")
        a = columns
        pulse_extra, pulses = {}, None
        if config.waveform is not None:
            from .pulse import waveform_columns

            if self.waveform_loader is None:
                raise ValueError("waveform profile requires a verified waveform loader")
            if self.acquisition.polarity != ("falling",) * 4 or self.acquisition.adc_bits != 14:
                raise ValueError(
                    "source-trained waveform DSP requires four falling 14-bit channels"
                )
            waves = self.waveform_loader(columns["entry_index"])
            a, pulse_extra, pulses = waveform_columns(columns, waves, config)
        n = len(a["entry_index"])
        qc = np.zeros((4, n), dtype=np.uint32)
        readable = np.zeros((4, n), dtype=bool)
        reasons = []
        channel_valid = []
        for ch in range(4):
            q, short, height, baseline, peak = [a[f"{key}_CH{ch}"] for key in BRANCH_FIELDS]
            observed = (a["ChannelMask"] & (1 << ch)) != 0
            finite = np.isfinite(np.stack([q, short, height, baseline, peak])).all(axis=0)
            qc[ch, ~observed] |= int(QualityFlag.MISSING_CHANNEL)
            qc[ch, observed & ~finite] |= int(QualityFlag.NONFINITE)
            qc[ch, observed & (q <= 0)] |= int(QualityFlag.NONPOSITIVE_CHARGE)
            rail_value = (
                baseline - height
                if self.acquisition.polarity[ch] == "falling"
                else ((2**self.acquisition.adc_bits - 1) - (baseline + height))
            )
            qc[ch, observed & (rail_value <= config.quality.rail_margin_adc)] |= int(
                QualityFlag.ADC_RAIL_PROXY
            )
            last_peak = (a["RecordLength"].astype(np.int64) - 1) * 2
            bad_peak = ~np.isfinite(peak) | (peak < 0) | (peak > last_peak) | (peak % 2 != 0)
            qc[ch, observed & ((peak <= 0) | (peak >= last_peak))] |= int(QualityFlag.PEAK_AT_EDGE)
            qc[
                ch,
                observed
                & (
                    (peak - 20 < 0)
                    | (peak + (200 if pulses is not None else 40) > a["RecordLength"] * 2)
                ),
            ] |= int(QualityFlag.GATE_CLIPPED)
            qc[ch, observed & bad_peak] |= int(QualityFlag.TIME_INVALID)
            bad_baseline = (
                ~np.isfinite(baseline)
                | (baseline < 0)
                | (baseline > 2**self.acquisition.adc_bits - 1)
            )
            for bounds in self.settings.baseline_bounds:
                if bounds.channel == ch:
                    bad_baseline |= (baseline < bounds.low_adc) | (baseline > bounds.high_adc)
            qc[ch, observed & bad_baseline] |= int(QualityFlag.BASELINE_OUTLIER)
            alias_bad = np.isfinite(q) & np.isfinite(short) & (q != short)
            if pulses is not None:
                alias_bad = np.zeros(n, bool)
                qc[ch, observed & ~pulses["gate_valid"][:, ch]] |= int(QualityFlag.GATE_CLIPPED)
                qc[
                    ch, observed & ((pulses["q60"][:, ch] <= 0) | (pulses["height"][:, ch] <= 0))
                ] |= int(QualityFlag.NONPOSITIVE_CHARGE)
            # Do not throw away finite values when schema data are inconsistent.
            channel_valid.append(
                observed & finite & ~bad_peak & ~bad_baseline & ~alias_bad & (height >= 0)
            )
            # Charge validity and saturation are not prerequisites for height evidence.
            readable[ch] = (
                observed & np.isfinite(height) & (height >= 0) & ~bad_baseline & ~bad_peak
            )
        signals = {}
        for ch in (2, 3):
            observed = (a["ChannelMask"] & (1 << ch)) != 0
            active = readable[ch].copy()
            scopes = [s for s in self.settings.signal_scopes if s.channel == ch]
            if scopes:
                scope_valid = np.zeros(n, dtype=bool)
                for scope in scopes:
                    if scope.segment_id == segment_id:
                        scope_valid |= (a["local_ns"] >= scope.start_ns) & (
                            a["local_ns"] < scope.stop_ns
                        )
                active &= scope_valid
            threshold = getattr(config.veto, f"ch{ch}_threshold_adc")
            signals[ch] = np.where(
                ~observed,
                SIGNAL_CODES["unobserved"],
                np.where(
                    ~active,
                    SIGNAL_CODES["invalid"],
                    np.where(a[f"PulseHeight_CH{ch}"] >= threshold, 1, 0),
                ),
            ).astype(np.uint8)
        if config.veto.mode == "legacy_inband_veto":
            if self.legacy_signals is None:
                raise ValueError("legacy mode requires provenance-matched per-channel cache")
            legacy = self.legacy_signals.signals_for(segment_id, a, config.veto)
            for ch in (2, 3):
                # Invalid scope/unobserved states remain explicit even in legacy imports.
                good = signals[ch] < 2
                signals[ch][good] = legacy[ch][good]
        main_mask = qc[0] | qc[1]
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            q0 = np.where((a["ChannelMask"] & 1) != 0, a["Charge_CH0"], np.nan)
            q1 = np.where((a["ChannelMask"] & 2) != 0, a["Charge_CH1"], np.nan)
            qsum = q0 + q1
            asym = np.full(n, np.nan)
            np.divide(q0 - q1, qsum, out=asym, where=np.isfinite(qsum) & (qsum > 0))
            dt = a["PulseStart_T0_CH0"] - a["PulseStart_T0_CH1"]
            dt = np.where((a["ChannelMask"] & 3) == 3, dt, np.nan)
        valid = channel_valid[0] & channel_valid[1]
        finite_main = np.isfinite(qsum) & np.isfinite(asym) & np.isfinite(dt)
        main_mask[~np.isfinite(qsum) | ~np.isfinite(dt)] |= int(QualityFlag.NONFINITE)
        valid &= finite_main
        reasons.append(("main scalar missing, malformed, or nonfinite", ~valid))
        for enabled, bit, message in (
            (
                config.quality.require_positive_main_charge,
                QualityFlag.NONPOSITIVE_CHARGE,
                "nonpositive main charge",
            ),
            (
                config.quality.reject_main_rail_proxy,
                QualityFlag.ADC_RAIL_PROXY,
                "main ADC rail proxy",
            ),
            (config.quality.reject_gate_clipping, QualityFlag.GATE_CLIPPED, "main gate clipped"),
        ):
            if enabled:
                failure = (main_mask & int(bit)) != 0
                valid &= ~failure
                reasons.append((message, failure))
        if config.quality.max_main_peak_difference_ns is not None:
            failure = abs(dt) > config.quality.max_main_peak_difference_ns
            main_mask[failure] |= int(QualityFlag.MAIN_TIMING)
            valid &= ~failure
            reasons.append(("main peak difference exceeds configured limit", failure))
        if config.quality.main_min_height_adc is not None:
            failure = (a["PulseHeight_CH0"] < config.quality.main_min_height_adc[0]) | (
                a["PulseHeight_CH1"] < config.quality.main_min_height_adc[1]
            )
            valid &= ~failure
            reasons.append(("main height below configured threshold", failure))
        if config.quality.max_abs_asymmetry is not None:
            failure = abs(asym) > config.quality.max_abs_asymmetry
            valid &= ~failure
            reasons.append(("main asymmetry exceeds configured limit", failure))
        if pulses is None:
            energy, status, index = self.calibrations.convert(
                q0, q1, a["local_ns"], segment_id, config, self.acquisition
            )
        else:
            energy = pulses["charge"].copy()
            status = np.zeros(n, dtype=np.uint8)
            index = np.full(n, -1, dtype=np.int32)
        status[~valid] = ENERGY_STATUS_CODES["invalid"]
        output = dict(
            qsum_adc_sample=qsum,
            asymmetry=asym,
            main_peak_difference_ns=dt,
            main_quality_mask=main_mask,
            signal_ch2=signals[2],
            signal_ch3=signals[3],
            energy_value=energy,
            energy_status=status,
            energy_calibration_index=index,
        )
        output.update(pulse_extra)
        return output, qc, valid, channel_valid, reasons, a

    def build_batch(self, batch: ColumnBatch, config) -> ColumnBatch:
        output, *_ = self._calculate(batch.columns, batch.segment.segment_id, config)
        return ColumnBatch(
            batch.segment, batch.entry_start, batch.entry_stop, dict(batch.columns) | output
        )

    def build_record(self, record: SourceRecord, config) -> EventFeatures:
        columns = record_columns(record)
        out, qc, valid, channel_valid, failures, columns = self._calculate(
            columns, record.segment_id, config
        )
        channels = []
        upstream_main_failure = False
        for ch, original in enumerate(record.channels):
            if config.waveform is not None and record.channel_mask & (1 << ch):
                original = original.validated_replace(
                    **{
                        field: finite_or_none(columns[f"{branch}_CH{ch}"][0])
                        for branch, field in BRANCH_FIELDS.items()
                    },
                    status="valid",
                    qc_mask=0,
                    reason=None,
                )
            observed = bool(record.channel_mask & (1 << ch))
            status = (
                "unobserved" if not observed else ("valid" if channel_valid[ch][0] else "invalid")
            )
            if original.status != "valid":
                status = original.status
            if ch < 2:
                out["main_quality_mask"][0] |= original.qc_mask
                upstream_main_failure |= original.status != "valid"
                if config.quality.reject_main_rail_proxy:
                    upstream_main_failure |= bool(original.qc_mask & QualityFlag.ADC_RAIL_PROXY)
                if config.quality.reject_gate_clipping:
                    upstream_main_failure |= bool(original.qc_mask & QualityFlag.GATE_CLIPPED)
            elif original.status == "unobserved":
                out[f"signal_ch{ch}"][0] = SIGNAL_CODES["unobserved"]
            elif original.qc_mask & (QualityFlag.BASELINE_OUTLIER | QualityFlag.TIME_INVALID) or (
                original.status == "invalid"
                and all(getattr(original, field) is not None for field in BRANCH_FIELDS.values())
            ):
                # Invalid for an unspecified cause is not a verified height measurement.
                out[f"signal_ch{ch}"][0] = SIGNAL_CODES["invalid"]
            channels.append(
                original.validated_replace(
                    status=status,
                    qc_mask=int(qc[ch, 0]) | original.qc_mask,
                    reason=None
                    if status == "valid"
                    else (
                        original.reason
                        or "missing/nonfinite scalar or inconsistent schema3 peak/baseline/alias"
                    ),
                )
            )
        if upstream_main_failure:
            valid[0] = False
            out["energy_status"][0] = ENERGY_STATUS_CODES["invalid"]
            failures.append(("upstream main scalar quality is invalid", np.array([True])))
        states = {v: k for k, v in SIGNAL_CODES.items()}
        signals = tuple(
            ChannelSignal(
                channel=ch,
                state=states[int(out[f"signal_ch{ch}"][0])],
                threshold_adc=getattr(config.veto, f"ch{ch}_threshold_adc"),
                reason=f"{config.veto.mode}; threshold >= in ADC; independent of main quality",
                pulse_peak_times_ns=(float(columns[f"PulseStart_T0_CH{ch}"][0]),)
                if out[f"signal_ch{ch}"][0] == 1 and config.veto.mode == "recorded_peak_or"
                else (),
            )
            for ch in (2, 3)
        )
        i = int(out["energy_calibration_index"][0])
        calibration_id = config.calibrations[i].calibration_id if i >= 0 else None
        energy_state = {v: k for k, v in ENERGY_STATUS_CODES.items()}[int(out["energy_status"][0])]
        return EventFeatures(
            **record.model_dump(include=set(SourceRecord.model_fields) - {"channels"}),
            channels=tuple(channels),
            feature_config_hash=feature_config_hash(
                config,
                self.settings,
                self.acquisition,
                legacy_dependency_hash=self.legacy_signals.dependency_hash
                if self.legacy_signals is not None
                else None,
            ),
            qsum_adc_sample=finite_or_none(out["qsum_adc_sample"][0]),
            asymmetry=finite_or_none(out["asymmetry"][0]),
            main_peak_difference_ns=finite_or_none(out["main_peak_difference_ns"][0]),
            main_quality_mask=int(out["main_quality_mask"][0]),
            feature_status="valid" if valid[0] else "invalid",
            invalid_reasons=tuple(message for message, mask in failures if mask[0]),
            calibration_id=calibration_id,
            energy=MeasuredEnergy(
                value=finite_or_none(out["energy_value"][0]),
                unit=config.prompt.unit,
                status=energy_state,
                calibration_id=calibration_id,
                reason=None
                if energy_state == "valid"
                else "main quality or calibration validity/range failed",
            ),
            veto_signals=signals,
        )


def record_columns(record):
    a = {
        "entry_index": record.source.entry_index,
        "local_ns": record.local_ns,
        "EventID": record.event_id,
        "SyncTime_TTT": record.ttt,
        "ChannelMask": record.channel_mask,
        "RecordLength": record.record_length_samples,
        "BoardEventCounter": record.board_event_counter or 0,
    }
    for ch in record.channels:
        for branch, field in BRANCH_FIELDS.items():
            value = getattr(ch, field)
            a[f"{branch}_CH{ch.channel}"] = np.nan if value is None else value
    return {key: np.array([value], dtype=SCALAR_DTYPES[key]) for key, value in a.items()}


def record_from_batch(batch, row: int, *, run_number=None) -> SourceRecord:
    if type(row) is not int or not 0 <= row < batch.entry_stop - batch.entry_start:
        raise IndexError(row)
    a = batch.columns
    channels = []
    for ch in range(4):
        observed = bool(int(a["ChannelMask"][row]) & (1 << ch))
        values = {
            field: finite_or_none(a[f"{branch}_CH{ch}"][row]) if observed else None
            for branch, field in BRANCH_FIELDS.items()
        }
        status = (
            "unobserved"
            if not observed
            else ("valid" if all(v is not None for v in values.values()) else "invalid")
        )
        channels.append(
            ChannelScalars(
                channel=ch,
                status=status,
                **values,
                qc_mask=int(QualityFlag.MISSING_CHANNEL)
                if not observed
                else (int(QualityFlag.NONFINITE) if status == "invalid" else 0),
                reason=None if status == "valid" else "source missing/nonfinite scalar",
            )
        )
    segment = batch.segment
    return SourceRecord(
        source=SourceEventRef.create(
            segment.file_sha256,
            segment.tree_cycle,
            int(a["entry_index"][row]),
            tree_name=segment.tree_name,
        ),
        segment_id=segment.segment_id,
        event_id=int(a["EventID"][row]),
        board_event_counter=int(a["BoardEventCounter"][row]),
        run_number=run_number,
        ttt=int(a["SyncTime_TTT"][row]),
        local_ns=int(a["local_ns"][row]),
        channel_mask=int(a["ChannelMask"][row]),
        record_length_samples=int(a["RecordLength"][row]),
        channels=tuple(channels),
    )
