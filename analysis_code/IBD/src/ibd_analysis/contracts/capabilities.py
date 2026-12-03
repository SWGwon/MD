from typing import Literal

from .base import ContractModel, Text


class Capability(ContractModel):
    status: Literal["available", "partial", "unavailable", "unknown", "uncalibrated"]
    reason: Text
    evidence: tuple[Text, ...] = ()


class Capabilities(ContractModel):
    scalar_analysis: Capability = Capability(status="available", reason="schema3 scalar records")
    waveforms: Capability = Capability(status="unavailable", reason="RAW not linked")
    psd: Capability = Capability(status="unavailable", reason="schema3 ShortCharge aliases Charge")
    mev_calibration: Capability = Capability(
        status="uncalibrated", reason="no validated calibration"
    )
    daq_live_time: Capability = Capability(status="unknown", reason="no DAQ busy/live scaler")
    complete_muon_history: Capability = Capability(
        status="unavailable", reason="ch2/3 are record-only; history is observed_muon_tags"
    )
    legacy_inband_tags: Capability = Capability(
        status="unavailable", reason="no provenance-matched legacy tag cache"
    )
