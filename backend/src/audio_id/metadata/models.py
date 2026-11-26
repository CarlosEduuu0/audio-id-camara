from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Session:
    camara_code: int
    event_type: str
    location: str
    started_at: datetime
    duration_s: int
    transcript_url: str
    split: str | None = None
    id: int | None = None


@dataclass(frozen=True)
class TranscriptItem:
    item_number: int
    offset_s: float
    speaker: str | None
    qualification: str | None
    annotation: str | None
    phase: str | None
    session_id: int | None = None


@dataclass(frozen=True)
class Recording:
    session_id: int
    block_number: int
    started_at: datetime
    requested_duration_s: float
    decoded_duration_s: float | None = None
    audio_path: str | None = None
    id: int | None = None
