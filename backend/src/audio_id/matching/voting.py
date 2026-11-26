from dataclasses import dataclass

import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG, FingerprintConfig
from audio_id.fingerprint.pipeline import Fingerprints, fingerprint_signal
from audio_id.index.base import FingerprintIndex, Matches


@dataclass(frozen=True)
class Candidate:
    session_id: int
    delta_frames: int
    votes: int


def vote(query: Fingerprints, matches: Matches) -> list[Candidate]:
    if len(matches.query_index) == 0:
        return []
    deltas = matches.ref_offset.astype(np.int64) - query.offsets[matches.query_index].astype(np.int64)
    pairs = np.column_stack((matches.session_id.astype(np.int64), deltas))
    unique, votes = np.unique(pairs, axis=0, return_counts=True)
    order = np.argsort(-votes, kind="stable")
    return [
        Candidate(session_id=session, delta_frames=delta, votes=count)
        for (session, delta), count in zip(unique[order].tolist(), votes[order].tolist())
    ]


def query_audio(
    signal: np.ndarray, index: FingerprintIndex, cfg: FingerprintConfig = DEFAULT_CONFIG
) -> tuple[Fingerprints, Matches, list[Candidate]]:
    fingerprints = fingerprint_signal(signal, cfg)
    matches = index.lookup(fingerprints.hashes)
    return fingerprints, matches, vote(fingerprints, matches)
