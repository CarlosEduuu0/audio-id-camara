from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from audio_id.ingestion.catalog import assign_splits, catalog_sessions, download_session_audio
from audio_id.ingestion.scraper import CamaraClient
from audio_id.metadata.models import Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore

FIXTURES = Path(__file__).parent.parent / "fixtures"


class FixtureHttp:
    def __init__(self):
        self.calls: list[str] = []

    def __call__(self, url: str, params: dict[str, str] | None) -> bytes:
        self.calls.append(url)
        if url.endswith("default.asp"):
            return (FIXTURES / "event_list_2025-06-11.html").read_bytes()
        if url.endswith("Resultado.asp"):
            return (FIXTURES / "transcript_575679.html").read_bytes()
        raise AssertionError(url)


class FakeAudioClient:
    def __init__(self):
        self.requested: list[tuple[int, datetime, datetime]] = []
        self.downloads: list[Path] = []

    def request_audio_url(self, code: int, start: datetime, end: datetime, description: str) -> str:
        self.requested.append((code, start, end))
        return f"https://example.invalid/{code}_{start:%H%M%S}.mp3"

    def download(self, url: str, dest: Path) -> None:
        self.downloads.append(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"mp3")


@pytest.fixture
def store(tmp_path):
    return SqliteMetadataStore(tmp_path / "metadata.sqlite")


def add_session(store, code: int, started_at: datetime, hours: int) -> int:
    session_id = store.upsert_session(
        Session(
            camara_code=code,
            event_type="Plenário - Sessão Deliberativa",
            location="Plenário da Câmara dos Deputados",
            started_at=started_at,
            duration_s=hours * 3600,
            transcript_url=f"https://x/Resultado.asp?txtCodigo={code}",
        )
    )
    items = [
        TranscriptItem(item_number=i + 1, offset_s=i * 1800.0, speaker=f"S{i}", qualification="Deputado", annotation=None, phase=None)
        for i in range(hours * 2 + 1)
    ]
    store.replace_transcript(session_id, items)
    return session_id


def test_catalog_keeps_only_deliberative_plenary(store):
    client = CamaraClient(FixtureHttp(), delay_s=0, sleep=lambda s: None)
    ids = catalog_sessions(client, store, date(2025, 6, 11), date(2025, 6, 11))
    sessions = store.list_sessions()
    assert [s.camara_code for s in sessions] == [575679]
    assert ids == [sessions[0].id]
    assert len(store.list_transcript(ids[0])) == 836


def test_catalog_skips_sessions_already_cataloged(store):
    http = FixtureHttp()
    client = CamaraClient(http, delay_s=0, sleep=lambda s: None)
    catalog_sessions(client, store, date(2025, 6, 11), date(2025, 6, 11))
    transcript_calls = sum(url.endswith("Resultado.asp") for url in http.calls)
    catalog_sessions(client, store, date(2025, 6, 11), date(2025, 6, 11))
    assert sum(url.endswith("Resultado.asp") for url in http.calls) == transcript_calls


def test_assign_splits_most_recent_first(store):
    ids = [add_session(store, code, datetime(2025, 6, day, 14), 1) for code, day in [(1, 1), (2, 2), (3, 3), (4, 4)]]
    assign_splits(store, n_base=2, n_holdout=1)
    assert [s.camara_code for s in store.list_sessions("base")] == [3, 4]
    assert [s.camara_code for s in store.list_sessions("holdout")] == [2]
    assert store.get_session(ids[0]).split is None


def test_download_creates_one_recording_per_block(store, tmp_path):
    session_id = add_session(store, 10, datetime(2025, 6, 11, 14), 6)
    client = FakeAudioClient()
    recordings = download_session_audio(client, store, session_id, tmp_path / "audio")
    assert len(recordings) == len(client.requested) >= 3
    assert all(end - start <= timedelta(hours=2, minutes=50) for _, start, end in client.requested)
    assert [r.block_number for r in store.list_recordings(session_id)] == list(range(1, len(recordings) + 1))
    first = store.list_recordings(session_id)[0]
    assert first.started_at == datetime(2025, 6, 11, 14)
    assert Path(first.audio_path) == tmp_path / "audio" / "10" / "block_1.mp3"


def test_download_skips_existing_files(store, tmp_path):
    session_id = add_session(store, 10, datetime(2025, 6, 11, 14), 6)
    first_client = FakeAudioClient()
    download_session_audio(first_client, store, session_id, tmp_path / "audio")
    second_client = FakeAudioClient()
    download_session_audio(second_client, store, session_id, tmp_path / "audio")
    assert second_client.requested == []
    assert len(store.list_recordings(session_id)) == len(first_client.requested)


def test_download_respects_custom_block_span(store, tmp_path):
    session_id = add_session(store, 11, datetime(2025, 6, 11, 14), 3)
    client = FakeAudioClient()
    download_session_audio(client, store, session_id, tmp_path / "audio", max_span=timedelta(hours=1))
    assert all(end - start <= timedelta(hours=1) for _, start, end in client.requested)
    assert len(client.requested) == 3


def test_download_keeps_existing_layout_when_block_span_changes(store, tmp_path):
    session_id = add_session(store, 12, datetime(2025, 6, 11, 14), 6)
    download_session_audio(FakeAudioClient(), store, session_id, tmp_path / "audio")
    before = store.list_recordings(session_id)
    second = FakeAudioClient()
    after = download_session_audio(second, store, session_id, tmp_path / "audio", max_span=timedelta(hours=1))
    assert second.requested == []
    assert [(r.block_number, r.started_at, r.requested_duration_s) for r in after] == [
        (r.block_number, r.started_at, r.requested_duration_s) for r in before
    ]
