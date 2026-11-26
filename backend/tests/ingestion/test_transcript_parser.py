from datetime import date, datetime
from pathlib import Path

import pytest

from audio_id.ingestion.transcript_parser import (
    is_plenary_deliberative,
    parse_event_list,
    parse_horario,
    parse_transcript,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
TRANSCRIPT_URL = "https://imagem.camara.leg.br/internet/audio/Resultado.asp?txtCodigo=575679"


@pytest.fixture(scope="module")
def transcript():
    html = (FIXTURES / "transcript_575679.html").read_text(encoding="utf-8")
    return parse_transcript(html, 575679, TRANSCRIPT_URL)


@pytest.fixture(scope="module")
def events():
    return parse_event_list((FIXTURES / "event_list_2025-06-11.html").read_text(encoding="utf-8"))


def test_event_list_contains_plenary_sessions(events):
    by_code = {e.camara_code: e for e in events}
    deliberative = by_code[575679]
    assert deliberative.description == "Plenário - Sessão Deliberativa"
    assert deliberative.date == date(2025, 6, 11)
    assert is_plenary_deliberative(deliberative)
    solemn = by_code[575669]
    assert solemn.description.startswith("Plenário - Sessão Não Deliberativa")
    assert not is_plenary_deliberative(solemn)


def test_event_list_rows_have_location_and_time(events):
    row = next(e for e in events if e.camara_code == 575702)
    assert row.location == "Anexo II, Plenário 04"
    assert row.time.isoformat() == "17:24:14"


def test_transcript_header(transcript):
    session = transcript.session
    assert session.camara_code == 575679
    assert session.event_type == "Plenário - Sessão Deliberativa"
    assert session.started_at == datetime(2025, 6, 11, 14, 6, 54)
    assert session.duration_s == 48404
    assert session.location == "Plenário da Câmara dos Deputados"
    assert session.transcript_url == TRANSCRIPT_URL


def test_transcript_items(transcript):
    items = {i.item_number: i for i in transcript.items}
    assert len(transcript.items) == 836
    assert items[2].speaker is None
    assert items[2].phase == "BREVES COMUNICAÇÕES"
    assert items[3].speaker == "Silas Câmara"
    assert items[3].qualification == "Deputado"
    assert items[3].offset_s == 48.0
    assert items[3].phase == "BREVES COMUNICAÇÕES"
    assert items[236].speaker == "Nikolas Ferreira"
    assert items[236].offset_s == 18178.0
    assert items[836].speaker is None
    assert items[836].offset_s == 48404.0
    assert items[836].annotation == "-FIM DA SESSÃO-"


def test_parse_horario():
    assert parse_horario("2025,6,11,14,6,54") == datetime(2025, 6, 11, 14, 6, 54)
    assert parse_horario("2025,6,12,3,33,38") == datetime(2025, 6, 12, 3, 33, 38)
