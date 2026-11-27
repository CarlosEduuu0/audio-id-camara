import io
import subprocess
import wave
from datetime import datetime
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pytest
from fastapi.testclient import TestClient

from audio_id.api.app import create_app
from audio_id.api.settings import Settings
from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.pipeline import fingerprint_signal
from audio_id.index.memory import MemoryIndex
from audio_id.metadata.models import Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore


def pink_noise(seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * cfg.sample_rate)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum /= np.sqrt(np.arange(len(spectrum)) + 1)
    signal = np.fft.irfft(spectrum, n)
    return (0.5 * signal / np.abs(signal).max()).astype(np.float32)


def wav_bytes(signal: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(cfg.sample_rate)
        handle.writeframes((np.clip(signal, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


@pytest.fixture(scope="module")
def source():
    return pink_noise(60, 0)


def make_client(tmp_path: Path, source: np.ndarray, **overrides) -> TestClient:
    store = SqliteMetadataStore(tmp_path / "metadata.sqlite")
    session_id = store.upsert_session(
        Session(
            camara_code=575679,
            event_type="Plenário - Sessão Deliberativa",
            location="Plenário da Câmara dos Deputados",
            started_at=datetime(2025, 6, 11, 14),
            duration_s=60,
            transcript_url="https://example.invalid/roteiro",
        )
    )
    store.replace_transcript(
        session_id,
        [TranscriptItem(item_number=1, offset_s=0.0, speaker="Ana", qualification="Deputada", annotation=None, phase=None)],
    )
    index = MemoryIndex()
    index.add(session_id, fingerprint_signal(source))
    values = dict(
        index_backend="memory",
        database_url=None,
        fp_dir=tmp_path,
        metadata_db=tmp_path / "metadata.sqlite",
        max_upload_mb=20,
        max_query_s=120.0,
    )
    values.update(overrides)
    return TestClient(create_app(Settings(**values), index=index, store=store))


def excerpt(source: np.ndarray, start_s: float, seconds: float) -> np.ndarray:
    start = int(start_s / cfg.hop_s) * cfg.hop_length
    return source[start : start + int(seconds * cfg.sample_rate)]


def post(client: TestClient, data: bytes, extra: dict | None = None):
    return client.post("/api/query", files={"file": ("audio.wav", data, "audio/wav")}, data=extra or {})


def test_query_contained_excerpt(tmp_path, source):
    response = post(make_client(tmp_path, source), wav_bytes(excerpt(source, 10, 8)))
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "contained"
    assert body["source_notice"] == "Fonte: Câmara dos Deputados"
    segment = body["segments"][0]
    assert segment["session_code"] == 575679
    assert segment["speaker"] == "Ana"
    assert segment["source_start"].startswith("2025-06-11T14:00:1")


def test_query_accepts_only_file_field(tmp_path, source):
    client = make_client(tmp_path, source)
    data = wav_bytes(excerpt(source, 10, 8))
    assert post(client, data, {"speaker": "Outro"}).json() == post(client, data).json()


def test_rejects_oversized_upload(tmp_path, source):
    response = post(make_client(tmp_path, source, max_upload_mb=1), b"\0" * (2 * 1024 * 1024))
    assert response.status_code == 413
    assert response.json()["detail"] == "file exceeds 1 MB"


def test_rejects_too_long_audio(tmp_path, source):
    response = post(make_client(tmp_path, source, max_query_s=5.0), wav_bytes(pink_noise(6, 3)))
    assert response.status_code == 413
    assert response.json()["detail"] == "audio exceeds 5 seconds"


def test_undecodable_returns_422(tmp_path, source):
    response = post(make_client(tmp_path, source), b"definitely not audio")
    assert response.status_code == 422
    assert response.json()["detail"] == "could not decode audio"


def test_missing_file_returns_422(tmp_path, source):
    assert make_client(tmp_path, source).post("/api/query").status_code == 422


def test_silence_upload(tmp_path, source):
    body = post(make_client(tmp_path, source), wav_bytes(np.zeros(5 * cfg.sample_rate, dtype=np.float32))).json()
    assert (body["kind"], body["reason"]) == ("not_found", "insufficient_audio")


def test_accepts_compressed_upload(tmp_path, source):
    wav = tmp_path / "in.wav"
    wav.write_bytes(wav_bytes(excerpt(source, 20, 8)))
    ogg = tmp_path / "in.ogg"
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "libopus", "-b:a", "32k", str(ogg)],
        check=True,
    )
    response = make_client(tmp_path, source).post("/api/query", files={"file": ("a.ogg", ogg.read_bytes(), "audio/ogg")})
    assert response.json()["kind"] == "contained"


def test_coverage_lists_sessions_and_notice(tmp_path, source):
    body = make_client(tmp_path, source).get("/api/coverage").json()
    assert body["source_notice"] == "Fonte: Câmara dos Deputados"
    assert body["total_hours"] == pytest.approx(60 / 3600, abs=1e-3)
    assert body["sessions"] == [
        {
            "session_code": 575679,
            "event_type": "Plenário - Sessão Deliberativa",
            "started_at": "2025-06-11T14:00:00",
            "duration_s": 60,
            "transcript_url": "https://example.invalid/roteiro",
        }
    ]


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("INDEX_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    monkeypatch.setenv("MAX_UPLOAD_MB", "7")
    settings = Settings.from_env()
    assert (settings.index_backend, settings.database_url, settings.max_upload_mb) == ("postgres", "postgresql://u:p@h/db", 7)
    assert settings.fp_dir == Path("data/fingerprints")
    assert settings.max_query_s == 120.0
