from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from audio_id.ingestion.catalog import assign_splits, catalog_sessions, download_session_audio, download_sessions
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
    ids = catalog_sessions(client, store, date(2025, 6, 11), date(2025, 6, 11)).session_ids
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


class FailingAudioClient(FakeAudioClient):
    def __init__(self, fail_on_call: int):
        super().__init__()
        self.fail_on_call = fail_on_call

    def request_audio_url(self, code, start, end, description):
        if len(self.requested) + 1 == self.fail_on_call:
            self.requested.append((code, start, end))
            raise RuntimeError("server failed")
        return super().request_audio_url(code, start, end, description)


def assert_contiguous(recordings, start, end):
    assert recordings[0].started_at == start
    for current, following in zip(recordings, recordings[1:]):
        assert current.started_at + timedelta(seconds=current.requested_duration_s) == following.started_at
    last = recordings[-1]
    assert last.started_at + timedelta(seconds=last.requested_duration_s) == end
    assert all(Path(r.audio_path).exists() for r in recordings)


def test_download_resumes_partial_session(store, tmp_path):
    session_id = add_session(store, 13, datetime(2025, 6, 11, 14), 3)
    with pytest.raises(RuntimeError):
        download_session_audio(FailingAudioClient(fail_on_call=2), store, session_id, tmp_path / "audio", max_span=timedelta(hours=1))
    resumed_client = FakeAudioClient()
    recordings = download_session_audio(resumed_client, store, session_id, tmp_path / "audio", max_span=timedelta(hours=1))
    assert len(recordings) == 3
    assert [start for _, start, _ in resumed_client.requested] == [datetime(2025, 6, 11, 15), datetime(2025, 6, 11, 16)]
    assert_contiguous(store.list_recordings(session_id), datetime(2025, 6, 11, 14), datetime(2025, 6, 11, 17))


def test_download_replans_after_missing_file_with_new_span(store, tmp_path):
    session_id = add_session(store, 14, datetime(2025, 6, 11, 14), 6)
    first = download_session_audio(FakeAudioClient(), store, session_id, tmp_path / "audio")
    Path(first[1].audio_path).unlink()
    client = FakeAudioClient()
    download_session_audio(client, store, session_id, tmp_path / "audio", max_span=timedelta(hours=1))
    stored = store.list_recordings(session_id)
    assert stored[0].requested_duration_s == first[0].requested_duration_s
    assert all(r.requested_duration_s <= 3600 for r in stored[1:])
    assert_contiguous(stored, datetime(2025, 6, 11, 14), datetime(2025, 6, 11, 20))
    assert client.requested[0][1] == first[1].started_at


class BrokenTranscriptHttp(FixtureHttp):
    def __call__(self, url, params):
        if url.endswith("Resultado.asp"):
            self.calls.append(url)
            return b"<html>broken</html>"
        return super().__call__(url, params)


def test_catalog_reports_failed_sessions_and_continues(store):
    client = CamaraClient(BrokenTranscriptHttp(), delay_s=0, sleep=lambda s: None)
    result = catalog_sessions(client, store, date(2025, 6, 11), date(2025, 6, 11))
    assert result.session_ids == []
    assert result.failed_codes == [575679]


def test_download_sessions_continues_after_failure(store, tmp_path):
    first = add_session(store, 21, datetime(2025, 6, 11, 14), 2)
    second = add_session(store, 22, datetime(2025, 6, 12, 14), 2)

    class FailFirstSession(FakeAudioClient):
        def request_audio_url(self, code, start, end, description):
            if code == 21:
                raise RuntimeError("server failed")
            return super().request_audio_url(code, start, end, description)

    failed = download_sessions(FailFirstSession(), store, [store.get_session(first), store.get_session(second)], tmp_path / "audio")
    assert failed == [21]
    assert len(store.list_recordings(second)) >= 1


def test_download_blocks_overlap_except_the_last(store, tmp_path):
    session_id = add_session(store, 30, datetime(2025, 6, 11, 14), 3)
    client = FakeAudioClient()
    recordings = download_session_audio(
        client, store, session_id, tmp_path / "audio", max_span=timedelta(hours=1), overlap=timedelta(seconds=30)
    )
    assert [r.started_at for r in recordings] == [datetime(2025, 6, 11, h) for h in (14, 15, 16)]
    assert [r.requested_duration_s for r in recordings] == [3630.0, 3630.0, 3600.0]
    assert [end for _, _, end in client.requested] == [
        datetime(2025, 6, 11, 15, 0, 30),
        datetime(2025, 6, 11, 16, 0, 30),
        datetime(2025, 6, 11, 17),
    ]


def test_download_resumes_overlapping_blocks(store, tmp_path):
    session_id = add_session(store, 31, datetime(2025, 6, 11, 14), 3)
    span, overlap = timedelta(hours=1), timedelta(seconds=30)
    with pytest.raises(RuntimeError):
        download_session_audio(
            FailingAudioClient(fail_on_call=2), store, session_id, tmp_path / "audio", max_span=span, overlap=overlap
        )
    client = FakeAudioClient()
    recordings = download_session_audio(client, store, session_id, tmp_path / "audio", max_span=span, overlap=overlap)
    assert [start for _, start, _ in client.requested] == [datetime(2025, 6, 11, 15), datetime(2025, 6, 11, 16)]
    assert [r.block_number for r in recordings] == [1, 2, 3]
    again = FakeAudioClient()
    download_session_audio(again, store, session_id, tmp_path / "audio", max_span=span, overlap=overlap)
    assert again.requested == []
