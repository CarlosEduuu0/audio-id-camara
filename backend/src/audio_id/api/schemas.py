from datetime import datetime

from pydantic import BaseModel


class SegmentOut(BaseModel):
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


class VerdictOut(BaseModel):
    kind: str
    reason: str | None
    segments: list[SegmentOut]
    cut_points_s: list[float]
    coverage: float
    query_duration_s: float
    source_notice: str


class SessionOut(BaseModel):
    session_code: int
    event_type: str
    started_at: datetime
    duration_s: int
    transcript_url: str


class CoverageOut(BaseModel):
    sessions: list[SessionOut]
    total_hours: float
    source_notice: str
