"""Read the small S00 presentation fixture, without inventing analysis output."""

import json
from pathlib import Path

from ibd_analysis.contracts import (
    AnalysisResult,
    DatasetManifest,
    EventFeatures,
    VetoTag,
    WaveformLookup,
)

from .controller import GuiController
from .viewmodels import CandidateQuery, EventDetail, GuiSnapshot, PlotSeries, PlotView, PreviewScope


class FixtureRows:
    """In-memory adapter exclusively for the three S00 example rows."""

    def __init__(self, pairs):
        self.pairs = tuple(pairs)
        self.index = {p.pair_id: i for i, p in enumerate(self.pairs)}

    def row_count(self):
        return len(self.pairs)

    def get_rows(self, offset, limit):
        return self.pairs[offset : offset + limit]

    def find_row(self, pair_id):
        return self.index.get(pair_id)


def load_fixture(root: Path) -> GuiSnapshot:
    manifest = DatasetManifest.read_json(root / "manifest.json")
    result = AnalysisResult.read_json(root / "result.json")
    if manifest.kind != "synthetic" or result.result_kind != "synthetic_fixture":
        raise ValueError("fixture launcher accepts synthetic data only; observed results need S06")

    def read_rows(name, model):
        return tuple(model.from_json(json.dumps(v)) for v in json.loads((root / name).read_text()))

    events = read_rows("events.json", EventFeatures)
    tags = {v.source.source_id: v for v in read_rows("tags.json", VetoTag)}
    lookups = {v.source.source_id: v for v in read_rows("waveform_lookups.json", WaveformLookup)}
    details = tuple(
        EventDetail(e, tags[e.source.source_id], lookups[e.source.source_id]) for e in events
    )
    # Plot supplied row values only. There is no histogram, selection or rate calculation here.
    pairs = result.candidates
    pair_ids = tuple(p.pair_id for p in pairs)
    charts = (
        PlotView(
            "S00 대표 3쌍 · Qp–Qd",
            "Prompt [ADC_sample]",
            "Delayed [ADC_sample]",
            (
                PlotSeries(
                    "대표 pair",
                    tuple(p.prompt_energy.value for p in pairs),
                    tuple(p.delayed_energy.value for p in pairs),
                    pair_ids,
                ),
            ),
            "점 선택 → stable ID 후보 선택. 겹치는 점은 후보표에서 구분합니다.",
        ),
        PlotView(
            "S00 대표 3쌍 · Δt",
            "대표 row 번호",
            "Δt [μs]",
            (
                PlotSeries(
                    "대표 pair",
                    tuple(range(1, len(pairs) + 1)),
                    tuple(p.dt_ns / 1000 for p in pairs),
                    pair_ids,
                ),
            ),
            "50 / 100 / 80 μs는 지정된 예시입니다. 전체 Δt 분포가 아닙니다.",
        ),
    )
    dq_charts = []
    for field, label, unit in (
        ("baseline_adc", "채널 baseline", "ADC"),
        ("height_adc", "채널 peak height", "ADC"),
    ):
        series = []
        for segment in manifest.segments:
            part = next(f.part for f in manifest.files if f.file_id == segment.file_id)
            for channel in range(4):
                observed = [
                    e
                    for e in events
                    if e.segment_id == segment.segment_id
                    and getattr(e.channels[channel], field) is not None
                ]
                series.append(
                    PlotSeries(
                        f"part{part:02d} ch{channel}",
                        tuple(e.local_ns / 1000 for e in observed),
                        tuple(getattr(e.channels[channel], field) for e in observed),
                    )
                )
        dq_charts.append(
            PlotView(
                f"S00 scalar · {label}",
                "segment local time [μs]",
                f"{label} [{unit}]",
                tuple(series),
                "독립 segment별 scalar 예시. 시간/part 경계를 이어 그리지 않습니다.",
            )
        )
    return GuiSnapshot(
        manifest,
        result,
        FixtureRows(pairs),
        tuple(
            PreviewScope(
                s.segment_id,
                0,
                s.elapsed_ns,
                "S00의 16 record 중 해당 segment 전체; 끝 record 포함",
            )
            for s in manifest.segments
        ),
        "S00 개발용 합성 fixture · 실제 DAY4 분석 결과 아님 · 대표 3쌍, 전수 search 아님",
        charts=charts,
        dq_charts=tuple(dq_charts),
        diagnostics=details,
    )


class FixtureController(GuiController):
    def __init__(self, snapshot):
        super().__init__(snapshot, query_enabled=True)
        self._details = {d.event.source.source_id: d for d in snapshot.diagnostics}
        self.query_requested.connect(self._query)
        self.detail_requested.connect(self._detail)

    def _query(self, token: int, query: CandidateQuery):
        parts = {f.file_id: f.part for f in self.snapshot.manifest.files}
        pairs = [
            p
            for p in self.snapshot.result.candidates
            if (query.state == "all" or p.selection_state == query.state)
            and query.text.casefold()
            in (
                f"{p.pair_id} {p.prompt.source_id} {p.delayed.source_id} "
                f"part{parts[p.prompt.file_id]:02d} {p.prompt.entry_index} "
                f"{p.delayed.entry_index}"
            ).casefold()
        ]

        def key(pair):
            if query.sort_key == "part":
                return parts[pair.prompt.file_id]
            if query.sort_key in ("prompt_entry", "delayed_entry"):
                return getattr(pair, query.sort_key.split("_")[0]).entry_index
            if query.sort_key.endswith("_energy"):
                value = getattr(pair, query.sort_key).value
                return (value is None, value if value is not None else 0)
            return getattr(pair, query.sort_key)

        pairs.sort(key=lambda p: (key(p), p.pair_id), reverse=query.descending)
        self.deliver_rows(token, FixtureRows(pairs))

    def _detail(self, token, pair):
        try:
            self.deliver_details(
                token, self._details[pair.prompt.source_id], self._details[pair.delayed.source_id]
            )
        except (LookupError, ValueError) as exc:
            self.fail_details(token, str(exc))
