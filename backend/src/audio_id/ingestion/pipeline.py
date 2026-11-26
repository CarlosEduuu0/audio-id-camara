import logging
from datetime import timedelta
from pathlib import Path

import numpy as np

from audio_id.fingerprint.config import FingerprintConfig
from audio_id.fingerprint.decode import decode_file
from audio_id.fingerprint.pipeline import fingerprint_signal
from audio_id.ingestion.catalog import AudioClient, download_session_audio
from audio_id.metadata.store import MetadataStore

logger = logging.getLogger(__name__)

DURATION_TOLERANCE_S = 1.0
DEFAULT_BLOCK_SPAN = timedelta(minutes=10)
DEFAULT_BLOCK_OVERLAP = timedelta(seconds=30)


def fingerprint_path(fp_dir: Path, session_id: int) -> Path:
    return Path(fp_dir) / f"{session_id}.npz"


def _save_atomically(path: Path, hashes: np.ndarray, offsets: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    with open(partial, "wb") as handle:
        np.savez(handle, hashes=hashes, offsets=offsets)
    partial.replace(path)


def ingest_session(
    store: MetadataStore,
    session_id: int,
    audio_dir: Path,
    fp_dir: Path,
    cfg: FingerprintConfig,
    client: AudioClient | None = None,
    keep_audio: bool = False,
    max_span: timedelta = DEFAULT_BLOCK_SPAN,
    overlap: timedelta = DEFAULT_BLOCK_OVERLAP,
) -> int:
    target = fingerprint_path(fp_dir, session_id)
    if target.exists():
        with np.load(target) as data:
            return len(data["hashes"])
    if client is not None:
        download_session_audio(
            client, store, session_id, audio_dir, max_span, keep_processed=False, overlap=overlap
        )
    session = store.get_session(session_id)
    recordings = store.list_recordings(session_id)
    if not recordings:
        raise ValueError(f"session {session_id} has no recordings")
    missing = [r.block_number for r in recordings if not r.audio_path or not Path(r.audio_path).exists()]
    if missing:
        raise FileNotFoundError(f"session {session_id} is missing audio for blocks {missing}")
    hashes: list[np.ndarray] = []
    offsets: list[np.ndarray] = []
    durations: dict[int, float] = {}
    for recording in recordings:
        signal = decode_file(Path(recording.audio_path), cfg.sample_rate)
        decoded_s = len(signal) / cfg.sample_rate
        durations[recording.id] = decoded_s
        if abs(decoded_s - recording.requested_duration_s) > DURATION_TOLERANCE_S:
            logger.warning(
                "session %s block %d: decoded duration %.1fs differs from requested %.1fs",
                session.camara_code,
                recording.block_number,
                decoded_s,
                recording.requested_duration_s,
            )
        fingerprints = fingerprint_signal(signal, cfg)
        start_frame = round((recording.started_at - session.started_at).total_seconds() / cfg.hop_s)
        hashes.append(fingerprints.hashes)
        offsets.append((fingerprints.offsets.astype(np.int64) + start_frame).astype(np.uint32))
    all_hashes = np.concatenate(hashes)
    _save_atomically(target, all_hashes, np.concatenate(offsets))
    for recording in recordings:
        path = Path(recording.audio_path)
        if not keep_audio:
            path.unlink()
        store.update_recording(recording.id, durations[recording.id], str(path) if keep_audio else None)
    logger.info("session %s: %d hashes", session.camara_code, len(all_hashes))
    return len(all_hashes)
