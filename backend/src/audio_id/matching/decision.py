from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

import numpy as np

from audio_id.matching.segmentation import ACTIVITY_BIN_S, MatchingConfig, Segment
from audio_id.metadata.store import MetadataStore

SOURCE_NOTICE = "Fonte: Câmara dos Deputados"
MIN_AUDIBLE_S = 1.0
EDGE_TOLERANCE_S = 1.0
AUDIBLE_EDGE_TOLERANCE_S = 0.5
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


def _coverage(reports: list[SegmentReport], duration_s: float, active_bins: np.ndarray | None) -> float:
    if active_bins is not None:
        if len(active_bins) == 0:
            return 0.0
        inside = np.zeros(len(active_bins), dtype=bool)
        for report in reports:
            first = int(report.query_start_s / ACTIVITY_BIN_S)
            last = int(report.query_end_s / ACTIVITY_BIN_S)
            inside |= (active_bins >= first) & (active_bins <= last)
        return float(inside.mean())
    covered = 0.0
    reached = 0.0
    for report in sorted(reports, key=lambda r: r.query_start_s):
        start = max(report.query_start_s, reached)
        if report.query_end_s > start:
            covered += report.query_end_s - start
            reached = report.query_end_s
    return min(covered / duration_s, 1.0) if duration_s > 0 else 0.0


def _unmatched_edges_s(report: SegmentReport, duration_s: float, active_bins: np.ndarray | None) -> tuple[float, float]:
    if active_bins is None:
        return report.query_start_s, duration_s - report.query_end_s
    before = np.sum(active_bins < int(report.query_start_s / ACTIVITY_BIN_S))
    after = np.sum(active_bins > int(report.query_end_s / ACTIVITY_BIN_S))
    return float(before * ACTIVITY_BIN_S), float(after * ACTIVITY_BIN_S)


def _cut_points(
    reports: list[SegmentReport], duration_s: float, kind: VerdictKind, active_bins: np.ndarray | None
) -> list[float]:
    if kind != "edited":
        return []
    if len(reports) > 1:
        return [
            round((current.query_end_s + following.query_start_s) / 2, 3)
            for current, following in zip(reports, reports[1:])
        ]
    only = reports[0]
    before, after = _unmatched_edges_s(only, duration_s, active_bins)
    tolerance = EDGE_TOLERANCE_S if active_bins is None else AUDIBLE_EDGE_TOLERANCE_S
    edges = []
    if before > tolerance:
        edges.append(only.query_start_s)
    if after > tolerance:
        edges.append(only.query_end_s)
    return edges


def decide(
    segments: list[Segment],
    query_duration_s: float,
    cfg: MatchingConfig,
    hop_s: float,
    store: MetadataStore,
    active_bins: np.ndarray | None = None,
) -> Verdict:
    if query_duration_s < cfg.min_query_s:
        return Verdict(kind="not_found", reason="insufficient_audio", query_duration_s=query_duration_s)
    if active_bins is not None and len(active_bins) * ACTIVITY_BIN_S < MIN_AUDIBLE_S:
        return Verdict(kind="not_found", reason="insufficient_audio", query_duration_s=query_duration_s)
    if not segments:
        return Verdict(kind="not_found", reason="no_alignment", query_duration_s=query_duration_s)
    reports = [_report(s, hop_s, store) for s in sorted(segments, key=lambda s: s.q_start_frame)]
    coverage = _coverage(reports, query_duration_s, active_bins)
    kind: VerdictKind = "contained" if len(reports) == 1 and coverage >= cfg.min_coverage else "edited"
    return Verdict(
        kind=kind,
        reason=None,
        segments=reports,
        cut_points_s=_cut_points(reports, query_duration_s, kind, active_bins),
        coverage=coverage,
        query_duration_s=query_duration_s,
    )
