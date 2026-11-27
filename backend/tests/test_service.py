from datetime import datetime

import numpy as np
import pytest

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.pipeline import fingerprint_signal
from audio_id.index.memory import MemoryIndex
from audio_id.metadata.models import Session
from audio_id.metadata.sqlite_store import SqliteMetadataStore
from audio_id.service import verify


def pink_noise(seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * cfg.sample_rate)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum /= np.sqrt(np.arange(len(spectrum)) + 1)
    signal = np.fft.irfft(spectrum, n)
    return (0.5 * signal / np.abs(signal).max()).astype(np.float32)


@pytest.fixture(scope="module")
def source():
    return pink_noise(60, 0)


@pytest.fixture
def setup(tmp_path, source):
    store = SqliteMetadataStore(tmp_path / "metadata.sqlite")
    session_id = store.upsert_session(
        Session(
            camara_code=1,
            event_type="Plenário - Sessão Deliberativa",
            location="Plenário",
            started_at=datetime(2025, 6, 11, 14),
            duration_s=60,
            transcript_url="x",
        )
    )
    index = MemoryIndex()
    index.add(session_id, fingerprint_signal(source))
    return store, index


def cut(signal: np.ndarray, start_frame: int, seconds: float) -> np.ndarray:
    start = start_frame * cfg.hop_length
    return signal[start : start + int(seconds * cfg.sample_rate)]


def test_excerpt_is_contained(setup, source):
    store, index = setup
    verdict = verify(cut(source, 700, 10), index, store)
    assert verdict.kind == "contained"
    assert verdict.segments[0].session_code == 1


def test_splice_is_edited_with_cut_near_the_joint(setup, source):
    store, index = setup
    query = np.concatenate((cut(source, 300, 6), cut(source, 2500, 6)))
    verdict = verify(query, index, store)
    assert verdict.kind == "edited"
    assert len(verdict.segments) == 2
    assert abs(verdict.cut_points_s[0] - 6.0) <= 1.0


def test_unrelated_audio_is_not_found(setup):
    store, index = setup
    verdict = verify(pink_noise(10, 99), index, store)
    assert (verdict.kind, verdict.reason) == ("not_found", "no_alignment")


def test_silence_and_short_audio(setup):
    store, index = setup
    assert verify(np.zeros(5 * cfg.sample_rate, dtype=np.float32), index, store).reason == "insufficient_audio"
    assert verify(np.zeros(cfg.sample_rate, dtype=np.float32), index, store).reason == "insufficient_audio"


@pytest.mark.parametrize("padding_s", [1.0, 4.0])
def test_silence_padding_keeps_a_genuine_excerpt_contained(setup, source, padding_s):
    store, index = setup
    silence = np.zeros(int(padding_s * cfg.sample_rate), dtype=np.float32)
    verdict = verify(np.concatenate((silence, cut(source, 700, 5), silence)), index, store)
    assert verdict.kind == "contained"
    assert verdict.cut_points_s == []


def test_foreign_audio_appended_to_a_genuine_excerpt_is_edited(setup, source):
    store, index = setup
    verdict = verify(np.concatenate((cut(source, 700, 5), pink_noise(4, 77))), index, store)
    assert verdict.kind == "edited"
    assert abs(verdict.cut_points_s[0] - 5.0) <= 1.0
