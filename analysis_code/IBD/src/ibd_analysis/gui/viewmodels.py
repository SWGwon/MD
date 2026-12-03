"""Presentation payloads, not analysis algorithms or persistent contract extensions.

S06 supplies bounded, already prepared rows/charts/details on the Qt thread. No
widget opens ROOT, searches pairs, computes cutflow, or synthesizes waveforms.
"""

from dataclasses import dataclass

import numpy as np

from ibd_analysis.contracts import (
    AnalysisResult,
    CandidateRows,
    DatasetManifest,
    EventFeatures,
    VetoTag,
    WaveformLookup,
    validate_config_for_manifest,
    validate_event_context,
    validate_tag_config,
)


@dataclass(frozen=True)
class PreviewScope:
    segment_id: str
    start_ns: int
    stop_ns: int
    description: str


@dataclass(frozen=True)
class PlotSeries:
    name: str
    x: tuple[float, ...]
    y: tuple[float, ...]
    pair_ids: tuple[str, ...] = ()

    def __post_init__(self):
        if len(self.x) != len(self.y) or (self.pair_ids and len(self.pair_ids) != len(self.x)):
            raise ValueError("plot coordinates and pair IDs must have matching lengths")
        if not all(np.isfinite(v) for v in (*self.x, *self.y)):
            raise ValueError("plot points must be finite; missing measurements stay absent")


@dataclass(frozen=True)
class PlotView:
    title: str
    x_label: str
    y_label: str
    series: tuple[PlotSeries, ...] = ()
    note: str = "제공된 차트 없음"


@dataclass(frozen=True)
class EventDetail:
    event: EventFeatures
    tag: VetoTag
    lookup: WaveformLookup
    waveform: np.ndarray | None = None

    def __post_init__(self):
        source_id = self.event.source.source_id
        if self.tag.source.source_id != source_id or self.lookup.source.source_id != source_id:
            raise ValueError("detail source/tag/waveform mapping mismatch")
        if self.tag.segment_id != self.event.segment_id or self.tag.local_ns != self.event.local_ns:
            raise ValueError("detail tag time/segment mismatch")
        if self.event.veto_signals != (self.tag.ch2, self.tag.ch3):
            raise ValueError("detail signal/tag mismatch")
        if self.waveform is not None:
            if self.lookup.status != "available":
                raise ValueError("unverified/missing waveform must not be displayed")
            data = np.asarray(self.waveform)
            if data.dtype != np.uint16 or data.shape != (4, self.event.record_length_samples):
                raise ValueError("waveform must be uint16 [4, record_length_samples]")
            data = data.copy()
            data.flags.writeable = False
            object.__setattr__(self, "waveform", data)


@dataclass(frozen=True)
class CandidateQuery:
    text: str = ""
    state: str = "all"
    sort_key: str = "pair_id"
    descending: bool = False


@dataclass(frozen=True)
class JobView:
    state: str = "disconnected"
    stage: str = "S06 backend 미연결"
    completed: int = 0
    total: int | None = None
    config_hash: str | None = None
    message: str = "fixture 화면 탐색과 profile 저장을 사용할 수 있습니다."
    output_path: str | None = None
    checkpoint_path: str | None = None

    def __post_init__(self):
        if self.state not in {
            "disconnected",
            "idle",
            "running",
            "cancelling",
            "cancelled",
            "failed",
            "complete",
        }:
            raise ValueError("unknown job state")
        if self.completed < 0 or (self.total is not None and self.total < self.completed):
            raise ValueError("invalid job progress")


@dataclass(frozen=True)
class GuiSnapshot:
    manifest: DatasetManifest
    result: AnalysisResult
    rows: CandidateRows
    scopes: tuple[PreviewScope, ...]
    provenance: str
    charts: tuple[PlotView, ...] = ()
    dq_charts: tuple[PlotView, ...] = ()
    diagnostics: tuple[EventDetail, ...] = ()
    background_details: dict | None = None
    analysis_plots: dict | None = None

    def __post_init__(self):
        self.result.validate_manifest(self.manifest)
        validate_config_for_manifest(self.result.config, self.manifest)
        if self.rows.row_count() != self.result.candidate_count:
            raise ValueError("candidate store count differs from result")
        if self.result.status == "preview" and not self.scopes:
            raise ValueError("preview requires explicit part/time scope")
        segments = {s.segment_id: s for s in self.manifest.segments}
        for scope in self.scopes:
            segment = segments[scope.segment_id]
            if not 0 <= scope.start_ns < scope.stop_ns <= segment.elapsed_ns:
                raise ValueError("preview scope outside segment")
        for detail in self.diagnostics:
            validate_event_context(detail.event, segments[detail.event.segment_id])
            validate_tag_config(detail.tag, self.result.config)
