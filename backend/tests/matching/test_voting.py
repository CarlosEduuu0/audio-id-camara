import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.pipeline import Fingerprints, fingerprint_signal
from audio_id.index.base import Matches, empty_matches
from audio_id.index.memory import MemoryIndex
from audio_id.matching.voting import Candidate, query_audio, vote


def noise(seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (0.2 * rng.standard_normal(int(seconds * cfg.sample_rate))).astype(np.float32)


def synthetic(groups):
    offsets = np.arange(sum(count for _, _, count in groups), dtype=np.uint32)
    query = Fingerprints(np.zeros(len(offsets), dtype=np.uint32), offsets)
    sessions = np.concatenate([np.full(count, session, dtype=np.uint32) for session, _, count in groups])
    deltas = np.concatenate([np.full(count, delta) for _, delta, count in groups])
    ref = (offsets.astype(np.int64) + deltas).astype(np.uint32)
    return query, Matches(np.arange(len(offsets), dtype=np.int64), sessions, ref)


def test_vote_groups_by_session_and_delta():
    query, matches = synthetic([(2, 40, 5), (1, 100, 30)])
    assert vote(query, matches) == [Candidate(1, 100, 30), Candidate(2, 40, 5)]


def test_vote_handles_negative_delta():
    query = Fingerprints(np.zeros(3, dtype=np.uint32), np.array([50, 60, 70], dtype=np.uint32))
    matches = Matches(np.array([0, 1, 2]), np.array([4, 4, 4], dtype=np.uint32), np.array([10, 20, 30], dtype=np.uint32))
    assert vote(query, matches) == [Candidate(4, -40, 3)]


def test_vote_empty():
    assert vote(Fingerprints(np.empty(0, np.uint32), np.empty(0, np.uint32)), empty_matches()) == []


def test_query_audio_finds_excerpt_in_the_right_session():
    sessions = {1: noise(30, 1), 2: noise(30, 2)}
    index = MemoryIndex()
    for session_id, signal in sessions.items():
        index.add(session_id, fingerprint_signal(signal))
    start = 900 * cfg.hop_length
    excerpt = sessions[2][start : start + 5 * cfg.sample_rate]
    fingerprints, matches, candidates = query_audio(excerpt, index)
    assert len(fingerprints.hashes) > 0 and len(matches.query_index) > 0
    best, runner_up = candidates[0], candidates[1]
    assert best.session_id == 2
    assert abs(best.delta_frames - 900) <= 1
    assert best.votes >= 5 * runner_up.votes


def test_query_audio_silence():
    index = MemoryIndex()
    index.add(1, fingerprint_signal(noise(5, 1)))
    _, _, candidates = query_audio(np.zeros(cfg.sample_rate, dtype=np.float32), index)
    assert candidates == []


def test_vote_returns_only_the_strongest_candidates():
    query, matches = synthetic([(1, delta, 1) for delta in range(500)] + [(3, 7, 4)])
    candidates = vote(query, matches, limit=10)
    assert len(candidates) == 10
    assert candidates[0] == Candidate(3, 7, 4)
    assert len(vote(query, matches)) == 100


def test_vote_handles_large_negative_and_positive_deltas():
    offsets = np.array([3_000_000, 3_000_000, 0], dtype=np.uint32)
    query = Fingerprints(np.zeros(3, dtype=np.uint32), offsets)
    matches = Matches(
        np.array([0, 1, 2]), np.array([65535, 65535, 1], dtype=np.uint32), np.array([0, 0, 3_000_000], dtype=np.uint32)
    )
    assert vote(query, matches) == [Candidate(65535, -3_000_000, 2), Candidate(1, 3_000_000, 1)]
