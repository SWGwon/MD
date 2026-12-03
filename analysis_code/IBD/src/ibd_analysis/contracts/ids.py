"""Content IDs. No filesystem access, event lookup, or physical selection here."""

from typing import Self

from pydantic import TypeAdapter, model_validator

from .base import (
    ContractModel,
    FileID,
    NonNegativeInt,
    PositiveInt,
    Sha256,
    SourceID,
    Text,
    content_hash,
)


def file_id(file_sha256: str) -> str:
    return "file:sha256:" + TypeAdapter(Sha256).validate_python(file_sha256)


def source_event_id(file_sha256: str, tree_name: str, tree_cycle: int, entry_index: int) -> str:
    TypeAdapter(Sha256).validate_python(file_sha256)
    TypeAdapter(Text).validate_python(tree_name)
    TypeAdapter(PositiveInt).validate_python(tree_cycle)
    TypeAdapter(NonNegativeInt).validate_python(entry_index)
    if ";" in tree_name:
        raise ValueError("tree_name excludes cycle; supply tree_cycle separately")
    return "event:v1:" + content_hash(
        ["source-event", 1, file_sha256, tree_name, tree_cycle, entry_index]
    )


def segment_id(
    file_sha256: str, tree_name: str, tree_cycle: int, entry_start: int, entry_stop: int
) -> str:
    source_event_id(file_sha256, tree_name, tree_cycle, entry_start)
    TypeAdapter(PositiveInt).validate_python(entry_stop)
    if entry_stop <= entry_start:
        raise ValueError("segment entry range must be non-empty: start ≤ entry < stop")
    return "segment:v1:" + content_hash(
        ["segment", 1, file_sha256, tree_name, tree_cycle, entry_start, entry_stop]
    )


def candidate_pair_id(prompt_id: str, delayed_id: str) -> str:
    TypeAdapter(SourceID).validate_python(prompt_id)
    TypeAdapter(SourceID).validate_python(delayed_id)
    if prompt_id == delayed_id:
        raise ValueError("self-pairs are forbidden")
    return "pair:v1:" + content_hash(["ordered-pair", 1, prompt_id, delayed_id])


class SourceEventRef(ContractModel):
    file_sha256: Sha256
    file_id: FileID
    tree_name: Text = "phys_tree"
    tree_cycle: PositiveInt
    entry_index: NonNegativeInt
    source_id: SourceID

    @model_validator(mode="after")
    def consistent_ids(self) -> Self:
        if self.file_id != file_id(self.file_sha256):
            raise ValueError("file_id does not match full file SHA256")
        if self.source_id != source_event_id(
            self.file_sha256, self.tree_name, self.tree_cycle, self.entry_index
        ):
            raise ValueError("source_id does not match file/tree/cycle/entry")
        return self

    @classmethod
    def create(
        cls, sha256: str, tree_cycle: int, entry_index: int, tree_name: str = "phys_tree"
    ) -> Self:
        return cls(
            file_sha256=sha256,
            file_id=file_id(sha256),
            tree_name=tree_name,
            tree_cycle=tree_cycle,
            entry_index=entry_index,
            source_id=source_event_id(sha256, tree_name, tree_cycle, entry_index),
        )
