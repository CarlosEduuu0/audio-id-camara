import logging
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Protocol

from audio_id.ingestion.scraper import MAX_BLOCK_SPAN, CamaraClient, plan_blocks
from audio_id.ingestion.transcript_parser import is_plenary_deliberative
from audio_id.metadata.models import Recording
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


def catalog_sessions(client: CamaraClient, store: MetadataStore, start: date, end: date) -> list[int]:
    ids: list[int] = []
    for window_start, window_end in _windows(start, end):
        for event in client.list_events(window_start, window_end):
            if not is_plenary_deliberative(event):
                continue
            existing = store.get_session_by_code(event.camara_code)
            if existing is not None and store.list_transcript(existing.id):
                ids.append(existing.id)
                continue
            parsed = client.fetch_transcript(event.camara_code)
            session_id = store.upsert_session(parsed.session)
            store.replace_transcript(session_id, parsed.items)
            logger.info("cataloged session %s with %d transcript items", event.camara_code, len(parsed.items))
            ids.append(session_id)
    return ids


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


def download_session_audio(
    client: AudioClient,
    store: MetadataStore,
    session_id: int,
    audio_dir: Path,
    max_span: timedelta = MAX_BLOCK_SPAN,
) -> list[Recording]:
    existing = store.list_recordings(session_id)
    if existing and all(r.audio_path and Path(r.audio_path).exists() for r in existing):
        return existing
    session = store.get_session(session_id)
    times =[session.started_at + timedelta(seconds=item.offset_s) for item in store.list_transcript(session_id)]
    recordings: list[Recording] = []
    for number, (begin, end) in enumerate(plan_blocks(times, max_span), start=1):
        dest = Path(audio_dir) / str(session.camara_code) / f"block_{number}.mp3"
        if not dest.exists():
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
    return recordings
