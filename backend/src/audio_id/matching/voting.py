from dataclasses import dataclass

import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG, FingerprintConfig
from audio_id.fingerprint.pipeline import Fingerprints, fingerprint_signal
from audio_id.index.base import FingerprintIndex, Matches

DEFAULT_CANDIDATE_LIMIT = 100
SESSION_SHIFT = 32
DELTA_BIAS = 2**31
DELTA_MASK = 2**32 - 1


@dataclass(frozen=True)
class Candidate:
    session_id: int
    delta_frames: int
    votes: int


def vote(query: Fingerprints, matches: Matches, limit: int = DEFAULT_CANDIDATE_LIMIT) -> list[Candidate]:
    if len(matches.query_index) == 0:
        return []
    deltas = matches.ref_offset.astype(np.int64) - query.offsets[matches.query_index].astype(np.int64)
    keys = (matches.session_id.astype(np.int64) << SESSION_SHIFT) | (deltas + DELTA_BIAS)
    unique, votes = np.unique(keys, return_counts=True)
    order = np.argsort(-votes, kind="stable")[:limit]
    sessions = unique[order] >> SESSION_SHIFT
    best_deltas = (unique[order] & DELTA_MASK) - DELTA_BIAS
    return [
        Candidate(session_id=session, delta_frames=delta, votes=count)
        for session, delta, count in zip(sessions.tolist(), best_deltas.tolist(), votes[order].tolist())
    ]


def query_audio(
    signal: np.ndarray, index: FingerprintIndex, cfg: FingerprintConfig = DEFAULT_CONFIG
) -> tuple[Fingerprints, Matches, list[Candidate]]:
    fingerprints = fingerprint_signal(signal, cfg)
    matches = index.lookup(fingerprints.hashes)
    return fingerprints, matches, vote(fingerprints, matches)
