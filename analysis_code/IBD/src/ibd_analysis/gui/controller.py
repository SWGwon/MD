"""S06 handoff boundary: Qt signals carry requests, never launch a process here."""

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ibd_analysis.contracts import (
    AnalysisConfig,
    CandidatePair,
    CandidateRows,
    validate_config_for_manifest,
    validate_event_context,
    validate_tag_config,
)

from .viewmodels import CandidateQuery, EventDetail, GuiSnapshot, JobView


class GuiController(QObject):
    snapshot_changed = Signal(object)
    draft_changed = Signal()
    rows_changed = Signal(object)
    selection_changed = Signal(object)
    details_ready = Signal(object, object)
    details_failed = Signal(str)
    query_requested = Signal(int, object)
    detail_requested = Signal(int, object)
    action_requested = Signal(str, object)
    job_changed = Signal(object)

    def __init__(self, snapshot: GuiSnapshot, *, connected=False, query_enabled=False):
        super().__init__()
        self.snapshot = snapshot
        self.rows = snapshot.rows
        self.draft = snapshot.result.config
        self.draft_error: str | None = None
        self.connected = connected
        self.query_enabled = query_enabled
        self.selected_pair: CandidatePair | None = None
        self.query = CandidateQuery()
        self.query_token = 0
        self.detail_token = 0
        self.job = JobView()

    @property
    def dirty(self):
        return self.draft_error is not None or self.draft.fingerprint() != (
            self.snapshot.result.config_hash
        )

    @property
    def can_run(self):
        return (
            self.connected
            and self.draft_error is None
            and self.job.state not in ("running", "cancelling")
        )

    def set_draft(self, value: AnalysisConfig):
        # Revalidate even if an integration caller passes a mutable nested dict snapshot.
        config = AnalysisConfig.from_json(value.to_json())
        validate_config_for_manifest(config, self.snapshot.manifest)
        self.draft, self.draft_error = config, None
        self.draft_changed.emit()

    def invalidate_draft(self, reason: str):
        self.draft_error = reason
        self.draft_changed.emit()

    def load_profile(self, path: Path):
        self.set_draft(AnalysisConfig.read_json(path))

    def save_profile(self, path: Path):
        if self.draft_error:
            raise ValueError("잘못된 편집 내용을 먼저 수정해야 저장할 수 있습니다.")
        config = AnalysisConfig.from_json(self.draft.to_json())
        validate_config_for_manifest(config, self.snapshot.manifest)
        path = Path(path)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
            ) as handle:
                temporary = Path(handle.name)
                handle.write(config.to_json() + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def request_query(self, query: CandidateQuery):
        if not self.query_enabled:
            return
        self.query = query
        self.query_token += 1
        self.query_requested.emit(self.query_token, query)

    def deliver_rows(self, token: int, rows: CandidateRows):
        if token != self.query_token:
            return False
        self.rows = rows
        self.rows_changed.emit(rows)
        return True

    def select_pair(self, pair: CandidatePair | None):
        if pair is not None and pair.config_hash != self.snapshot.result.config_hash:
            raise ValueError("selected pair has stale result config")
        self.selected_pair = pair
        self.detail_token += 1
        self.selection_changed.emit(pair)
        if pair is not None:
            self.detail_requested.emit(self.detail_token, pair)

    def deliver_details(self, token: int, prompt: EventDetail, delayed: EventDetail):
        if token != self.detail_token or self.selected_pair is None:
            return False
        pair = self.selected_pair
        segments = {s.segment_id: s for s in self.snapshot.manifest.segments}
        for detail, ref, local_ns, tag in (
            (prompt, pair.prompt, pair.prompt_local_ns, pair.prompt_tag),
            (delayed, pair.delayed, pair.delayed_local_ns, pair.delayed_tag),
        ):
            if (
                detail.event.source != ref
                or detail.event.segment_id != pair.segment_id
                or detail.event.local_ns != local_ns
                or detail.tag.state != tag
            ):
                raise ValueError("selected pair and delivered event detail differ")
            validate_event_context(detail.event, segments[pair.segment_id])
            validate_tag_config(detail.tag, self.snapshot.result.config)
        self.details_ready.emit(prompt, delayed)
        return True

    def fail_details(self, token: int, message: str):
        if token == self.detail_token:
            self.details_failed.emit(message)

    def set_job(self, job: JobView):
        self.job = job
        self.job_changed.emit(job)

    def request_action(self, action: str):
        if not self.connected:
            return False
        if action in ("preview", "full") and not self.can_run:
            return False
        if action == "cancel" and self.job.state != "running":
            return False
        if action == "resume" and (
            self.job.state not in ("cancelled", "failed")
            or not self.job.checkpoint_path
            or self.draft_error
            or self.job.config_hash != self.draft.fingerprint()
            or not getattr(self, "resume_dependencies_match", True)
        ):
            return False
        self.action_requested.emit(action, self.draft)
        return True
