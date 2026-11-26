from datetime import datetime

import pytest

from audio_id.metadata.models import Recording, Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore


def make_session(code: int = 575679, started_at: datetime = datetime(2025, 6, 11, 14, 6, 54)) -> Session:
    return Session(
        camara_code=code,
        event_type="Plenário - Sessão Deliberativa",
        location="Plenário da Câmara dos Deputados",
        started_at=started_at,
        duration_s=12818,
        transcript_url=f"https://imagem.camara.leg.br/internet/audio/Resultado.asp?txtCodigo={code}",
    )


@pytest.fixture
def store(tmp_path):
    return SqliteMetadataStore(tmp_path / "metadata.sqlite")


def test_upsert_is_idempotent_by_code(store):
    first = store.upsert_session(make_session())
    second = store.upsert_session(make_session())
    assert first == second
    assert len(store.list_sessions()) == 1
    loaded = store.get_session_by_code(575679)
    assert loaded.id == first
    assert loaded.started_at == datetime(2025, 6, 11, 14, 6, 54)


def test_item_at_returns_last_speaker_before_offset(store):
    session_id = store.upsert_session(make_session())
    store.replace_transcript(
        session_id,
        [
            TranscriptItem(item_number=1, offset_s=0.0, speaker="A", qualification="Deputado", annotation=None, phase=None),
            TranscriptItem(item_number=2, offset_s=10.0, speaker=None, qualification=None, annotation=None, phase="BREVES COMUNICAÇÕES"),
            TranscriptItem(item_number=3, offset_s=20.0, speaker="B", qualification="Deputado", annotation=None, phase="BREVES COMUNICAÇÕES"),
        ],
    )
    assert store.item_at(session_id, 15.0).speaker == "A"
    assert store.item_at(session_id, 25.0).speaker == "B"
    assert store.item_at(session_id, -1.0) is None


def test_list_sessions_filters_by_split(store):
    a = store.upsert_session(make_session(1, datetime(2025, 6, 1, 14, 0, 0)))
    b = store.upsert_session(make_session(2, datetime(2025, 6, 2, 14, 0, 0)))
    store.set_split(a, "base")
    store.set_split(b, "holdout")
    assert [s.camara_code for s in store.list_sessions("base")] == [1]
    assert [s.camara_code for s in store.list_sessions("holdout")] == [2]
    assert len(store.list_sessions()) == 2


def test_recording_roundtrip(store):
    session_id = store.upsert_session(make_session())
    recording_id = store.add_recording(
        Recording(session_id=session_id, block_number=1, started_at=datetime(2025, 6, 11, 14, 6, 54), requested_duration_s=600.0)
    )
    store.update_recording(recording_id, decoded_duration_s=598.5, audio_path=None)
    recordings = store.list_recordings(session_id)
    assert len(recordings) == 1
    assert recordings[0].id == recording_id
    assert recordings[0].decoded_duration_s == 598.5
    assert recordings[0].audio_path is None


def test_delete_recordings_from_block(store):
    session_id = store.upsert_session(make_session())
    for n in (1, 2, 3):
        store.add_recording(
            Recording(session_id=session_id, block_number=n, started_at=datetime(2025, 6, 11, 14 + n), requested_duration_s=3600.0)
        )
    removed = store.delete_recordings_from(session_id, 2)
    assert [r.block_number for r in removed] == [2, 3]
    assert [r.block_number for r in store.list_recordings(session_id)] == [1]
