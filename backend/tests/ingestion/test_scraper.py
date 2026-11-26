from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import requests

from audio_id.ingestion.scraper import (
    TransientHttpError,
    REQUEST_DELAY_S,
    CamaraClient,
    plan_blocks,
    requests_http_get,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"


class FakeHttp:
    def __init__(self, responses: dict[str, bytes]):
        self.responses = responses
        self.calls: list[tuple[str, dict[str, str] | None]] = []

    def __call__(self, url: str, params: dict[str, str] | None) -> bytes:
        self.calls.append((url, params))
        for suffix, body in self.responses.items():
            if suffix in url:
                return body
        raise AssertionError(f"unexpected url {url}")


class SleepRecorder:
    def __init__(self):
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def make_client(responses: dict[str, bytes]) -> tuple[CamaraClient, FakeHttp, SleepRecorder]:
    http = FakeHttp(responses)
    sleep = SleepRecorder()
    return CamaraClient(http, delay_s=REQUEST_DELAY_S, sleep=sleep), http, sleep


def test_list_events_uses_get_form():
    client, http, _ = make_client({"default.asp": (FIXTURES / "event_list_2025-06-11.html").read_bytes()})
    events = client.list_events(date(2025, 6, 11), date(2025, 6, 11))
    url, params = http.calls[0]
    assert url.endswith("/internet/audio/default.asp")
    assert params["txtDt1"] == "11/06/2025"
    assert params["txtDt2"] == "11/06/2025"
    assert 575679 in {e.camara_code for e in events}


def test_client_sleeps_between_requests():
    client, _, sleep = make_client({"default.asp": (FIXTURES / "event_list_2025-06-11.html").read_bytes()})
    client.list_events(date(2025, 6, 11), date(2025, 6, 11))
    client.list_events(date(2025, 6, 11), date(2025, 6, 11))
    assert sleep.calls == [REQUEST_DELAY_S]


def test_fetch_transcript_parses_page():
    client, http, _ = make_client({"Resultado.asp": (FIXTURES / "transcript_575679.html").read_bytes()})
    parsed = client.fetch_transcript(575679)
    assert http.calls[0][1] == {"txtCodigo": "575679"}
    assert parsed.session.camara_code == 575679
    assert parsed.session.transcript_url.endswith("Resultado.asp?txtCodigo=575679")


def test_request_audio_url_extracts_mp3_link():
    client, http, _ = make_client({"copiaaudio.asp": b'<a href="mp3/TAudio_1_x.mp3">arquivo</a>'})
    url = client.request_audio_url(
        575679, datetime(2025, 6, 11, 19, 9, 52), datetime(2025, 6, 11, 19, 11, 8), "x" * 80
    )
    assert url == "https://imagem.camara.leg.br/internet/audio/mp3/TAudio_1_x.mp3"
    params = http.calls[0][1]
    assert params["codGravacao"] == "575679"
    assert params["hrInicio"] == "2025,6,11,19,9,52"
    assert params["hrFim"] == "2025,6,11,19,11,8"
    assert len(params["descEvento"]) == 50


def test_request_audio_url_raises_when_missing():
    client, _, _ = make_client({"copiaaudio.asp": b"<html>no audio here</html>"})
    with pytest.raises(RuntimeError):
        client.request_audio_url(1, datetime(2025, 1, 1, 10), datetime(2025, 1, 1, 11), "x")


def test_download_writes_file_atomically(tmp_path):
    client, _, _ = make_client({"TAudio": b"ID3fake-mp3-bytes"})
    dest = tmp_path / "a" / "block_1.mp3"
    client.download("https://imagem.camara.leg.br/internet/audio/mp3/TAudio_1.mp3", dest)
    assert dest.read_bytes() == b"ID3fake-mp3-bytes"
    assert not dest.with_suffix(".part").exists()


def test_plan_blocks_respects_max_span():
    start = datetime(2025, 6, 11, 14, 0, 0)
    times = [start + timedelta(minutes=30 * i) for i in range(13)]
    blocks = plan_blocks(times)
    assert all(end - begin <= timedelta(hours=2, minutes=50) for begin, end in blocks)
    assert blocks[0][0] == times[0]
    assert blocks[-1][1] == times[-1]
    assert all(blocks[i][1] == blocks[i + 1][0] for i in range(len(blocks) - 1))


def test_plan_blocks_single_time():
    t = datetime(2025, 6, 11, 14, 0, 0)
    assert plan_blocks([t]) == []


@pytest.mark.network
def test_live_short_cut(tmp_path):
    client = CamaraClient(requests_http_get(), delay_s=REQUEST_DELAY_S)
    url = client.request_audio_url(
        575679,
        datetime(2025, 6, 11, 19, 9, 52),
        datetime(2025, 6, 11, 19, 11, 8),
        "Plenário - Sessão Deliberativa",
    )
    dest = tmp_path / "cut.mp3"
    client.download(url, dest)
    assert 400_000 <= dest.stat().st_size <= 500_000
    assert dest.read_bytes()[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3")


def test_plan_blocks_splits_gap_longer_than_max_span():
    start = datetime(2025, 6, 11, 14, 0, 0)
    blocks = plan_blocks([start, start + timedelta(hours=7)])
    assert all(end - begin <= timedelta(hours=2, minutes=50) for begin, end in blocks)
    assert blocks[0][0] == start
    assert blocks[-1][1] == start + timedelta(hours=7)


class FlakyHttp:
    def __init__(self, failures: int):
        self.failures = failures
        self.calls = 0

    def __call__(self, url: str, params: dict[str, str] | None) -> bytes:
        self.calls += 1
        if self.calls <= self.failures:
            raise TransientHttpError("504 Gateway Timeout")
        return b'<a href="mp3/ok.mp3">x</a>'


def test_client_retries_transient_errors():
    http = FlakyHttp(failures=2)
    sleep = SleepRecorder()
    client = CamaraClient(http, delay_s=2.0, sleep=sleep, retries=3)
    url = client.request_audio_url(1, datetime(2025, 1, 1, 10), datetime(2025, 1, 1, 11), "x")
    assert url.endswith("mp3/ok.mp3")
    assert http.calls == 3
    assert sleep.calls == [2.0, 4.0]


def test_client_gives_up_after_retries():
    client = CamaraClient(FlakyHttp(failures=5), delay_s=0, sleep=lambda s: None, retries=2)
    with pytest.raises(TransientHttpError):
        client.request_audio_url(1, datetime(2025, 1, 1, 10), datetime(2025, 1, 1, 11), "x")


class FakeResponse:
    def __init__(self, status_code: int, content: bytes = b""):
        self.status_code = status_code
        self.content = content
        self.url = "https://example.invalid"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def test_mid_transfer_reset_is_transient(monkeypatch):
    def broken_get(self, url, params=None, timeout=None):
        raise requests.exceptions.ChunkedEncodingError("connection reset")

    monkeypatch.setattr(requests.Session, "get", broken_get)
    with pytest.raises(TransientHttpError):
        requests_http_get()("https://example.invalid", None)


def test_rate_limit_is_transient(monkeypatch):
    monkeypatch.setattr(requests.Session, "get", lambda self, url, params=None, timeout=None: FakeResponse(429))
    with pytest.raises(TransientHttpError):
        requests_http_get()("https://example.invalid", None)
