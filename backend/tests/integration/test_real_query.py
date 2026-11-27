from datetime import datetime, timedelta
from pathlib import Path

import pytest

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.decode import decode_file
from audio_id.index.memory import MemoryIndex
from audio_id.ingestion.scraper import REQUEST_DELAY_S, CamaraClient, requests_http_get
from audio_id.matching.voting import query_audio
from audio_id.metadata.sqlite_store import SqliteMetadataStore
from audio_id.service import verify

DATA = Path(__file__).resolve().parents[3] / "data"
PREFERRED_CODE = 575679


@pytest.mark.data
@pytest.mark.parametrize("seconds", [10, 76])
def test_real_excerpt_is_found(tmp_path, seconds):
    store = SqliteMetadataStore(DATA / "metadata.sqlite")
    index = MemoryIndex.from_directory(DATA / "fingerprints")
    indexed = [store.get_session(session_id) for session_id in index.session_ids()]
    preferred = next((s for s in indexed if s.camara_code == PREFERRED_CODE), None)
    session = preferred or indexed[0]
    start = datetime(2025, 6, 11, 19, 9, 52) if preferred else session.started_at + timedelta(minutes=10)
    client = CamaraClient(requests_http_get(), delay_s=REQUEST_DELAY_S)
    url = client.request_audio_url(session.camara_code, start, start + timedelta(seconds=seconds), session.event_type)
    path = tmp_path / "cut.mp3"
    client.download(url, path)
    _, _, candidates = query_audio(decode_file(path, cfg.sample_rate), index)
    best = candidates[0]
    runner_up = next(
        c for c in candidates[1:]
        if c.session_id != best.session_id or abs(c.delta_frames - best.delta_frames) > 100
    )
    expected_s = (start - session.started_at).total_seconds()
    print(f"session {session.camara_code}: delta {best.delta_frames * cfg.hop_s:.2f}s expected {expected_s:.0f}s "
          f"votes {best.votes} runner-up {runner_up.votes}")
    assert best.session_id == session.id
    assert abs(best.delta_frames * cfg.hop_s - expected_s) <= 1.0
    assert best.votes >= 5 * runner_up.votes


@pytest.mark.data
@pytest.mark.parametrize("block_number", [2, 4, 6])
def test_excerpt_across_a_block_boundary_is_contained(tmp_path, block_number):
    store = SqliteMetadataStore(DATA / "metadata.sqlite")
    session = store.get_session_by_code(PREFERRED_CODE)
    index = MemoryIndex.from_directory(DATA / "fingerprints")
    start = store.list_recordings(session.id)[block_number - 1].started_at - timedelta(seconds=10)
    client = CamaraClient(requests_http_get(), delay_s=REQUEST_DELAY_S)
    url = client.request_audio_url(session.camara_code, start, start + timedelta(seconds=20), session.event_type)
    path = tmp_path / "cut.mp3"
    client.download(url, path)
    verdict = verify(decode_file(path, cfg.sample_rate), index, store)
    print([(s.query_start_s, s.query_end_s, str(s.source_start), s.votes) for s in verdict.segments])
    assert verdict.kind == "contained"
    assert abs((verdict.segments[0].source_start - start).total_seconds()) <= 2.0
