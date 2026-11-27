import numpy as np

from audio_id.fingerprint.pipeline import Fingerprints
from audio_id.index.base import Matches, empty_matches
from audio_id.matching.segmentation import MatchingConfig, Segment, segment_matches

HOP_S = 0.016
CFG = MatchingConfig(delta_tolerance_frames=1, min_votes=5, max_gap_s=2.0, min_coverage=0.8, min_query_s=2.0)


def build(*groups):
    frames = np.concatenate([np.asarray(f, dtype=np.int64) for _, _, f in groups])
    sessions = np.concatenate([np.full(len(f), session, dtype=np.uint32) for session, _, f in groups])
    deltas = np.concatenate([np.broadcast_to(np.asarray(d, dtype=np.int64), len(f)) for _, d, f in groups])
    query = Fingerprints(np.zeros(len(frames), dtype=np.uint32), frames.astype(np.uint32))
    matches = Matches(np.arange(len(frames), dtype=np.int64), sessions, (frames + deltas).astype(np.uint32))
    return query, matches


def run(*groups, cfg: MatchingConfig = CFG) -> list[Segment]:
    return segment_matches(*build(*groups), cfg, HOP_S)


def test_single_diagonal_one_segment():
    assert run((1, 500, np.linspace(0, 600, 100).astype(int))) == [Segment(1, 500, 0, 600, 100)]


def test_two_diagonals_two_segments_ordered_by_query_time():
    late = (1, 9000, np.linspace(320, 600, 80).astype(int))
    early = (1, 500, np.linspace(0, 300, 60).astype(int))
    assert run(late, early) == [Segment(1, 500, 0, 300, 60), Segment(1, 9000, 320, 600, 80)]


def test_random_hits_produce_nothing():
    rng = np.random.default_rng(0)
    frames = rng.integers(0, 600, 200)
    deltas = rng.choice(10_000_000, 200, replace=False)
    assert run((1, deltas, frames)) == []


def test_empty_matches():
    query = Fingerprints(np.empty(0, np.uint32), np.empty(0, np.uint32))
    assert segment_matches(query, empty_matches(), CFG, HOP_S) == []


def test_delta_jitter_merged():
    frames = np.linspace(0, 600, 100).astype(int)
    deltas = np.where(np.arange(100) % 3 == 0, 501, 500)
    assert run((1, deltas, frames)) == [Segment(1, 500, 0, 600, 100)]


def test_tolerance_does_not_chain_neighbouring_deltas():
    cfg = MatchingConfig(delta_tolerance_frames=20, min_votes=50, max_gap_s=2.0, min_coverage=0.8, min_query_s=2.0)
    assert run((1, np.arange(200), np.arange(200) * 3), cfg=cfg) == []


def with_unmatched_audio(query, matches, frames):
    offsets = np.concatenate((query.offsets, np.asarray(frames, dtype=np.uint32)))
    return Fingerprints(np.zeros(len(offsets), dtype=np.uint32), offsets), matches


def test_audible_unmatched_gap_splits_one_alignment_into_two_segments():
    hits = np.concatenate((np.arange(0, 100, 5), np.arange(400, 500, 5)))
    query, matches = with_unmatched_audio(*build((1, 500, hits)), np.arange(100, 400, 3))
    assert segment_matches(query, matches, CFG, HOP_S) == [Segment(1, 500, 0, 95, 20), Segment(1, 500, 400, 495, 20)]


def test_silent_gap_keeps_one_segment():
    hits = np.concatenate((np.arange(0, 100, 5), np.arange(400, 500, 5)))
    assert run((1, 500, hits)) == [Segment(1, 500, 0, 495, 40)]


def test_short_audible_gap_keeps_one_segment():
    hits = np.concatenate((np.arange(0, 100, 5), np.arange(400, 500, 5)))
    query, matches = with_unmatched_audio(*build((1, 500, hits)), np.arange(100, 180, 3))
    assert segment_matches(query, matches, CFG, HOP_S) == [Segment(1, 500, 0, 495, 40)]


def test_short_run_below_min_votes_is_dropped():
    strong = np.arange(0, 100, 5)
    stray = np.array([900, 905])
    query, matches = with_unmatched_audio(*build((1, 500, np.concatenate((strong, stray)))), np.arange(100, 900, 3))
    assert segment_matches(query, matches, CFG, HOP_S) == [Segment(1, 500, 0, 95, 20)]


def test_weak_secondary_alignment_is_ignored():
    strong = (1, 500, np.linspace(0, 600, 100).astype(int))
    weak = (2, 70_000, np.arange(200, 242, 7))
    assert run(strong, weak) == [Segment(1, 500, 0, 600, 100)]


def test_same_delta_in_different_sessions_stays_separate():
    first = (1, 500, np.arange(0, 200, 4))
    second = (2, 500, np.arange(300, 500, 4))
    segments = run(first, second)
    assert [(s.session_id, s.votes) for s in segments] == [(1, 50), (2, 50)]


def test_duplicate_reference_hits_count_once():
    frames = np.linspace(0, 100, 17).astype(int)
    query, matches = build((1, 500, frames))
    doubled = Matches(
        np.concatenate((matches.query_index, matches.query_index)),
        np.concatenate((matches.session_id, matches.session_id)),
        np.concatenate((matches.ref_offset, matches.ref_offset + 1)),
    )
    cfg = MatchingConfig(delta_tolerance_frames=8, min_votes=30, max_gap_s=2.0, min_coverage=0.8, min_query_s=2.0)
    assert segment_matches(query, doubled, cfg, HOP_S) == []


def test_segment_shorter_than_half_second_is_dropped():
    assert run((1, 500, np.repeat([336, 337], 20))) == []
