"""S04-owned, strict sidecar settings; common contract 1.0.0 is unchanged."""

from typing import Self

from pydantic import model_validator

from ibd_analysis.contracts.base import ContractModel, Int64, NonNegativeInt, Positive, Text

VERSION = "s04-background-1"


class BackgroundConfig(ContractModel):
    shifts_ns: tuple[Int64, ...] = (1_000_000, 2_000_000, 5_000_000, 10_000_000)
    block_ns: NonNegativeInt = 60_000_000_000
    bootstrap_replicates: NonNegativeInt = 2000
    seed: NonNegativeInt = 404
    post_muon_min_ns: NonNegativeInt = 200_000
    post_muon_max_ns: NonNegativeInt = 2_000_000
    stability_basis: Text = "Fixed diagnostic blocks; stationarity within blocks unverified"
    minimum_block_shift_ratio: Positive = 20

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if not self.shifts_ns or any(type(s) is not int or s == 0 for s in self.shifts_ns):
            raise ValueError("nonzero integer shifts required")
        if len(set(self.shifts_ns)) != len(self.shifts_ns):
            raise ValueError("duplicate shifts would duplicate control evidence")
        if self.block_ns < self.minimum_block_shift_ratio * max(map(abs, self.shifts_ns)):
            raise ValueError("block must be substantially longer than the maximum shift")
        if self.bootstrap_replicates < 100:
            raise ValueError("at least 100 joint bootstrap replicates required")
        if self.post_muon_min_ns >= self.post_muon_max_ns:
            raise ValueError("post-muon diagnostic window requires min < max")
        return self
