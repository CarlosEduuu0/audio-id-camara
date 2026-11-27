import logging
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from audio_id.ingestion.scraper import MAX_BLOCK_SPAN, CamaraClient, plan_blocks
from audio_id.ingestion.transcript_parser import is_plenary_deliberative
from audio_id.metadata.models import Recording, Session
from audio_id.metadata.store import MetadataStore

logger = logging.getLogger(__name__)

LISTING_WINDOW = timedelta(days=31)


class AudioClient(Protocol):
    def request_audio_url(self, code: int, start, end, description: str) -> str: ...

    def download(self, url: str, dest: Path) -> None: ...


def _windows(start: date, end: date) -> list[tuple[date, date]]:
    windows = []
    cursor = start
    while cursor <= end:
        window_end = min(cursor + LISTING_WINDOW - timedelta(days=1), end)
        windows.append((cursor, window_end))
        cursor = window_end + timedelta(days=1)
    return windows


@dataclass(frozen=True)
class CatalogResult:
    session_ids: list[int]
    failed_codes: list[int]


def catalog_sessions(client: CamaraClient, store: MetadataStore, start: date, end: date) -> CatalogResult:
    ids: list[int] = []
    failed: list[int] = []
    for window_start, window_end in _windows(start, end):
        for event in client.list_events(window_start, window_end):
            if not is_plenary_deliberative(event):
                continue
            existing = store.get_session_by_code(event.camara_code)
            if existing is not None and store.list_transcript(existing.id):
                ids.append(existing.id)
                continue
            try:
                parsed = client.fetch_transcript(event.camara_code)
            except Exception:
                logger.exception("failed to catalog session %s", event.camara_code)
                failed.append(event.camara_code)
                continue
            session_id = store.upsert_session(parsed.session)
            store.replace_transcript(session_id, parsed.items)
            logger.info("cataloged session %s with %d transcript items", event.camara_code, len(parsed.items))
            ids.append(session_id)
    return CatalogResult(session_ids=ids, failed_codes=failed)


def download_sessions(
    client: AudioClient,
    store: MetadataStore,
    sessions: list[Session],
    audio_dir: Path,
    max_span: timedelta = MAX_BLOCK_SPAN,
    overlap: timedelta = timedelta(0),
) -> list[int]:
    failed: list[int] = []
    for session in sessions:
        try:
            recordings = download_session_audio(client, store, session.id, audio_dir, max_span, overlap=overlap)
            logger.info("session %s: %d blocks", session.camara_code, len(recordings))
        except Exception:
            logger.exception("failed to download session %s", session.camara_code)
            failed.append(session.camara_code)
    return failed


def assign_splits(store: MetadataStore, n_base: int, n_holdout: int) -> None:
    sessions = sorted(store.list_sessions(), key=lambda s: s.started_at, reverse=True)
    for index, session in enumerate(sessions):
        if index < n_base:
            split = "base"
        elif index < n_base + n_holdout:
            split = "holdout"
        else:
            split = None
        store.set_split(session.id, split)


def _end_of(recording: Recording) -> datetime:
    return recording.started_at + timedelta(seconds=recording.requested_duration_s)


def _is_available(recording: Recording, keep_processed: bool) -> bool:
    if recording.audio_path:
        return Path(recording.audio_path).exists()
    return keep_processed and recording.decoded_duration_s is not None


def _valid_prefix(
    recordings: list[Recording], start: datetime, keep_processed: bool, overlap: timedelta
) -> list[Recording]:
    prefix: list[Recording] = []
    expected_start = start
    for recording in sorted(recordings, key=lambda r: r.block_number):
        if recording.block_number != len(prefix) + 1 or recording.started_at != expected_start:
            break
        if not _is_available(recording, keep_processed):
            break
        prefix.append(recording)
        expected_start = _end_of(recording) - overlap
    return prefix


def download_session_audio(
    client: AudioClient,
    store: MetadataStore,
    session_id: int,
    audio_dir: Path,
    max_span: timedelta = MAX_BLOCK_SPAN,
    keep_processed: bool = True,
    overlap: timedelta = timedelta(0),
) -> list[Recording]:
    session = store.get_session(session_id)
    times = sorted(session.started_at + timedelta(seconds=item.offset_s) for item in store.list_transcript(session_id))
    if len(times) < 2:
        return []
    recordings = _valid_prefix(store.list_recordings(session_id), times[0], keep_processed, overlap)
    if recordings and _end_of(recordings[-1]) >= times[-1]:
        return recordings
    covered_until = _end_of(recordings[-1]) - overlap if recordings else times[0]
    for stale in store.delete_recordings_from(session_id, len(recordings) + 1):
        if stale.audio_path:
            Path(stale.audio_path).unlink(missing_ok=True)
    remaining = [covered_until] + [t for t in times if t > covered_until]
    for number, (begin, boundary) in enumerate(plan_blocks(remaining, max_span), start=len(recordings) + 1):
        end = min(boundary + overlap, times[-1])
        dest = Path(audio_dir) / str(session.camara_code) / f"block_{number}.mp3"
        url = client.request_audio_url(session.camara_code, begin, end, session.event_type)
        client.download(url, dest)
        logger.info("downloaded %s", dest)
        recording = Recording(
            session_id=session_id,
            block_number=number,
            started_at=begin,
            requested_duration_s=(end - begin).total_seconds(),
            audio_path=str(dest),
        )
        recording_id = store.add_recording(recording)
        recordings.append(replace(recording, id=recording_id))
        if end >= times[-1]:
            break
    return recordings
