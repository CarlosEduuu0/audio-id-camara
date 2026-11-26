from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from audio_id.matching.segmentation import MatchingConfig, Segment
from audio_id.metadata.store import MetadataStore

SOURCE_NOTICE = "Fonte: Câmara dos Deputados"
EDGE_TOLERANCE_S = 1.0
DURATION_TOLERANCE_S = 1.0

VerdictKind = Literal["contained", "edited", "not_found"]


@dataclass(frozen=True)
class SegmentReport:
    query_start_s: float
    query_end_s: float
    session_code: int
    event_type: str
    location: str
    source_start: datetime
    source_end: datetime
    speaker: str | None
    transcript_url: str
    approximate: bool
    votes: int


@dataclass(frozen=True)
class Verdict:
    kind: VerdictKind
    reason: str | None
    segments: list[SegmentReport] = field(default_factory=list)
    cut_points_s: list[float] = field(default_factory=list)
    coverage: float = 0.0
    query_duration_s: float = 0.0
    source_notice: str = SOURCE_NOTICE


def _report(segment: Segment, hop_s: float, store: MetadataStore) -> SegmentReport:
    session = store.get_session(segment.session_id)
    source_start_s = (segment.q_start_frame + segment.delta_frames) * hop_s
    source_end_s = (segment.q_end_frame + segment.delta_frames) * hop_s
    speaker = store.item_at(segment.session_id, source_start_s)
    approximate = any(
        r.decoded_duration_s is not None
        and abs(r.decoded_duration_s - r.requested_duration_s) > DURATION_TOLERANCE_S
        for r in store.list_recordings(segment.session_id)
    )
    return SegmentReport(
        query_start_s=round(segment.q_start_frame * hop_s, 3),
        query_end_s=round(segment.q_end_frame * hop_s, 3),
        session_code=session.camara_code,
        event_type=session.event_type,
        location=session.location,
        source_start=session.started_at + timedelta(seconds=round(source_start_s, 3)),
        source_end=session.started_at + timedelta(seconds=round(source_end_s, 3)),
        speaker=speaker.speaker if speaker else None,
        transcript_url=session.transcript_url,
        approximate=approximate,
        votes=segment.votes,
    )


def _coverage(reports: list[SegmentReport], duration_s: float) -> float:
    covered = 0.0
    reached = 0.0
    for report in sorted(reports, key=lambda r: r.query_start_s):
        start = max(report.query_start_s, reached)
        if report.query_end_s > start:
            covered += report.query_end_s - start
            reached = report.query_end_s
    return min(covered / duration_s, 1.0) if duration_s > 0 else 0.0


def _cut_points(reports: list[SegmentReport], duration_s: float, kind: VerdictKind) -> list[float]:
    if kind != "edited":
        return []
    if len(reports) > 1:
        return [
            round((current.query_end_s + following.query_start_s) / 2, 3)
            for current, following in zip(reports, reports[1:])
        ]
    only = reports[0]
    edges = []
    if only.query_start_s > EDGE_TOLERANCE_S:
        edges.append(only.query_start_s)
    if only.query_end_s < duration_s - EDGE_TOLERANCE_S:
        edges.append(only.query_end_s)
    return edges


def decide(
    segments: list[Segment], query_duration_s: float, cfg: MatchingConfig, hop_s: float, store: MetadataStore
) -> Verdict:
    if query_duration_s < cfg.min_query_s:
        return Verdict(kind="not_found", reason="insufficient_audio", query_duration_s=query_duration_s)
    if not segments:
        return Verdict(kind="not_found", reason="no_alignment", query_duration_s=query_duration_s)
    reports = [_report(s, hop_s, store) for s in sorted(segments, key=lambda s: s.q_start_frame)]
    coverage = _coverage(reports, query_duration_s)
    kind: VerdictKind = "contained" if len(reports) == 1 and coverage >= cfg.min_coverage else "edited"
    return Verdict(
        kind=kind,
        reason=None,
        segments=reports,
        cut_points_s=_cut_points(reports, query_duration_s, kind),
        coverage=coverage,
        query_duration_s=query_duration_s,
    )
