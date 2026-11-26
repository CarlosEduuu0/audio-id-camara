import logging
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pytest

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.ingestion.catalog import download_session_audio
from audio_id.ingestion.pipeline import ingest_session
from audio_id.metadata.models import Recording, Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
START = datetime(2025, 6, 11, 14, 0, 0)


def make_mp3(path: Path, seconds: int, seed: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    source = f"anoisesrc=color=pink:duration={seconds}:sample_rate=32000:seed={seed}:amplitude=0.5"
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", source, "-b:a", "48k", str(path)],
        check=True,
    )
    return path


@pytest.fixture
def prepared(tmp_path):
    store = SqliteMetadataStore(tmp_path / "metadata.sqlite")
    session_id = store.upsert_session(
        Session(
            camara_code=10,
            event_type="Plenário - Sessão Deliberativa",
            location="Plenário",
            started_at=START,
            duration_s=40,
            transcript_url="x",
        )
    )
    paths = []
    for number in (1, 2):
        path = make_mp3(tmp_path / "audio" / "10" / f"block_{number}.mp3", 20, number)
        store.add_recording(
            Recording(
                session_id=session_id,
                block_number=number,
                started_at=START + timedelta(seconds=20 * (number - 1)),
                requested_duration_s=20.0,
                audio_path=str(path),
            )
        )
        paths.append(path)
    return store, session_id, tmp_path / "audio", tmp_path / "fp", paths


def load(fp_dir: Path, session_id: int):
    with np.load(fp_dir / f"{session_id}.npz") as data:
        return data["hashes"], data["offsets"]


def test_offsets_are_session_relative(prepared):
    store, session_id, audio_dir, fp_dir, _ = prepared
    count = ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    hashes, offsets = load(fp_dir, session_id)
    boundary = round(20 / cfg.hop_s)
    assert count == len(hashes) == len(offsets) > 0
    assert hashes.dtype == np.uint32 and offsets.dtype == np.uint32
    assert (offsets < boundary).sum() > 0
    assert (offsets >= boundary).sum() > 0
    assert offsets.max() <= round(40.5 / cfg.hop_s)
    assert offsets[offsets >= boundary].min() <= boundary + 5


def test_decoded_duration_recorded(prepared):
    store, session_id, audio_dir, fp_dir, _ = prepared
    ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    for recording in store.list_recordings(session_id):
        assert abs(recording.decoded_duration_s - 20.0) < 0.2


def test_audio_deleted_unless_keep(prepared, tmp_path):
    store, session_id, audio_dir, fp_dir, paths = prepared
    ingest_session(store, session_id, audio_dir, fp_dir, cfg, keep_audio=True)
    assert all(path.exists() for path in paths)
    ingest_session(store, session_id, audio_dir, tmp_path / "fp2", cfg)
    assert not any(path.exists() for path in paths)
    assert all(r.audio_path is None for r in store.list_recordings(session_id))


def test_ingest_is_idempotent(prepared):
    store, session_id, audio_dir, fp_dir, _ = prepared
    first = ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    modified = (fp_dir / f"{session_id}.npz").stat().st_mtime_ns
    assert ingest_session(store, session_id, audio_dir, fp_dir, cfg) == first
    assert (fp_dir / f"{session_id}.npz").stat().st_mtime_ns == modified


def test_missing_audio_without_client_fails_and_keeps_nothing(prepared):
    store, session_id, audio_dir, fp_dir, paths = prepared
    paths[1].unlink()
    with pytest.raises(FileNotFoundError):
        ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    assert not (fp_dir / f"{session_id}.npz").exists()
    assert paths[0].exists()


def test_session_without_recordings_fails(prepared):
    store, _, audio_dir, fp_dir, _ = prepared
    other = store.upsert_session(
        Session(camara_code=11, event_type="x", location="x", started_at=START, duration_s=1, transcript_url="x")
    )
    with pytest.raises(ValueError):
        ingest_session(store, other, audio_dir, fp_dir, cfg)


def test_warns_when_decoded_duration_differs(prepared, caplog):
    store, session_id, audio_dir, fp_dir, paths = prepared
    make_mp3(paths[1], 10, 2)
    with caplog.at_level(logging.WARNING):
        ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    assert "differs from requested" in caplog.text


class RedownloadClient:
    def __init__(self, source: Path):
        self.source = source
        self.requested = 0

    def request_audio_url(self, code, start, end, description):
        self.requested += 1
        return "https://example.invalid/block.mp3"

    def download(self, url, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.source.read_bytes())


def add_transcript(store, session_id):
    store.replace_transcript(
        session_id,
        [
            TranscriptItem(item_number=n, offset_s=offset, speaker="A", qualification=None, annotation=None, phase=None)
            for n, offset in ((1, 0.0), (2, 40.0))
        ],
    )


def test_download_after_index_keeps_processed_blocks(prepared, tmp_path):
    store, session_id, audio_dir, fp_dir, _ = prepared
    add_transcript(store, session_id)
    ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    before = store.list_recordings(session_id)
    client = RedownloadClient(make_mp3(tmp_path / "source.mp3", 20, 3))
    download_session_audio(client, store, session_id, audio_dir)
    assert client.requested == 0
    assert store.list_recordings(session_id) == before


def test_ingest_redownloads_when_fingerprints_are_gone(prepared, tmp_path):
    store, session_id, audio_dir, fp_dir, _ = prepared
    add_transcript(store, session_id)
    ingest_session(store, session_id, audio_dir, fp_dir, cfg)
    (fp_dir / f"{session_id}.npz").unlink()
    client = RedownloadClient(make_mp3(tmp_path / "source.mp3", 40, 3))
    assert ingest_session(store, session_id, audio_dir, fp_dir, cfg, client=client) > 0
    assert client.requested > 0
