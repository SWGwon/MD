"""Versioned, finite JSON boundaries. Large numeric arrays use api.ColumnBatch."""

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal, Self, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

SCHEMA_VERSION = "1.0.0"
Int64 = Annotated[StrictInt, Field(ge=-(2**63), le=2**63 - 1)]
NonNegativeInt = Annotated[StrictInt, Field(ge=0, le=2**63 - 1)]
PositiveInt = Annotated[StrictInt, Field(gt=0, le=2**63 - 1)]
UInt64 = Annotated[StrictInt, Field(ge=0, le=2**64 - 1)]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
NonNegative = Annotated[Number, Field(ge=0)]
Positive = Annotated[Number, Field(gt=0)]
Text = Annotated[str, Field(strict=True, min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
FileID = Annotated[str, Field(pattern=r"^file:sha256:[0-9a-f]{64}$")]
SourceID = Annotated[str, Field(pattern=r"^event:v1:[0-9a-f]{64}$")]
PairID = Annotated[str, Field(pattern=r"^pair:v1:[0-9a-f]{64}$")]
SegmentID = Annotated[str, Field(pattern=r"^segment:v1:[0-9a-f]{64}$")]
EnergyUnit = Literal["ADC_sample", "nominal_NPE", "calibrated_NPE", "calibrated_MeV"]


def canonical_json(value: object) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def content_hash(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number: {value}")


class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
        allow_inf_nan=False,
        revalidate_instances="always",
    )
    schema_version: Literal["1.0.0"] = SCHEMA_VERSION

    @model_validator(mode="before")
    @classmethod
    def exact_literals(cls, value: object) -> object:
        if isinstance(value, dict):
            for name, field in cls.model_fields.items():
                if name not in value:
                    continue
                annotation = field.annotation
                if get_origin(annotation) is Literal and not any(
                    type(value[name]) is type(option) and value[name] == option
                    for option in get_args(annotation)
                ):
                    raise ValueError(f"{name}: expected exact literal type/value")
                if annotation is bool and type(value[name]) is not bool:
                    raise ValueError(f"{name}: expected JSON boolean")
        return value

    @model_validator(mode="after")
    def finite_json(self) -> Self:
        # Includes free-form embedded metadata; JSON must never silently replace NaN with null.
        json.dumps(self.model_dump(mode="python"), allow_nan=False, default=str)
        return self

    @classmethod
    def from_json(cls, value: str | bytes) -> Self:
        data = json.loads(value, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        return cls.model_validate(data)

    @classmethod
    def read_json(cls, path: str | Path) -> Self:
        return cls.from_json(Path(path).read_bytes())

    def to_json(self) -> str:
        return canonical_json(self)

    def fingerprint(self) -> str:
        return content_hash(self)

    def validated_replace(self, **changes: object) -> Self:
        """model_copy(update=...) skips validation; use this for GUI/config edits."""
        return type(self).model_validate(self.model_dump(mode="python") | changes)
