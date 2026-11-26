from dataclasses import dataclass

import numpy as np

from audio_id.fingerprint.pipeline import Fingerprints
from audio_id.index.base import Matches
from audio_id.matching.voting import DELTA_BIAS, DELTA_MASK, SESSION_SHIFT

MAX_OVERLAP_SHARE = 0.5
ACTIVITY_BIN_S = 0.1
MIN_SEGMENT_S = 0.5


@dataclass(frozen=True)
class MatchingConfig:
    delta_tolerance_frames: int
    min_votes: int
    max_gap_s: float
    min_coverage: float
    min_query_s: float


@dataclass(frozen=True)
class Segment:
    session_id: int
    delta_frames: int
    q_start_frame: int
    q_end_frame: int
    votes: int


def audible_bins(frames: np.ndarray, hop_s: float) -> np.ndarray:
    return np.unique((frames * hop_s / ACTIVITY_BIN_S).astype(np.int64))


DEFAULT_MATCHING = MatchingConfig(
    delta_tolerance_frames=8, min_votes=30, max_gap_s=2.0, min_coverage=0.8, min_query_s=2.0
)


def _alignment_groups(keys: np.ndarray, cfg: MatchingConfig) -> list[tuple[int, np.ndarray]]:
    order = np.argsort(keys, kind="stable")
    ordered = keys[order]
    unique, counts = np.unique(ordered, return_counts=True)
    lows = np.searchsorted(ordered, unique - cfg.delta_tolerance_frames, side="left")
    highs = np.searchsorted(ordered, unique + cfg.delta_tolerance_frames, side="right")
    seeds = np.flatnonzero(highs - lows >= cfg.min_votes)
    seeds = seeds[np.lexsort((unique[seeds], -(highs - lows)[seeds], -counts[seeds]))]
    claimed = np.zeros(len(ordered), dtype=bool)
    groups: list[tuple[int, np.ndarray]] = []
    for seed in seeds.tolist():
        low, high = int(lows[seed]), int(highs[seed])
        free = np.flatnonzero(~claimed[low:high]) + low
        if len(free) < cfg.min_votes:
            continue
        claimed[free] = True
        groups.append((int(unique[seed]), order[free]))
    return groups


def _runs(
    session_id: int,
    delta: int,
    frames: np.ndarray,
    query_hits: np.ndarray,
    active_bins: np.ndarray,
    cfg: MatchingConfig,
    hop_s: float,
) -> list[Segment]:
    order = np.argsort(frames, kind="stable")
    frames, query_hits = frames[order], query_hits[order]
    hit_bins = (frames * hop_s / ACTIVITY_BIN_S).astype(np.int64)
    between = np.searchsorted(active_bins, hit_bins[1:], side="left") - np.searchsorted(
        active_bins, hit_bins[:-1], side="right"
    )
    breaks = np.flatnonzero(between * ACTIVITY_BIN_S > cfg.max_gap_s) + 1
    segments = []
    for run, hits in zip(np.split(frames, breaks), np.split(query_hits, breaks)):
        votes = len(np.unique(hits))
        if votes >= cfg.min_votes and (run[-1] - run[0]) * hop_s >= MIN_SEGMENT_S:
            segments.append(Segment(session_id, delta, int(run[0]), int(run[-1]), votes))
    return segments


def _overlaps_too_much(first: Segment, second: Segment) -> bool:
    shared = min(first.q_end_frame, second.q_end_frame) - max(first.q_start_frame, second.q_start_frame) + 1
    smaller = min(first.q_end_frame - first.q_start_frame, second.q_end_frame - second.q_start_frame) + 1
    return shared > MAX_OVERLAP_SHARE * smaller


def segment_matches(query: Fingerprints, matches: Matches, cfg: MatchingConfig, hop_s: float) -> list[Segment]:
    if len(matches.query_index) == 0:
        return []
    query_frames = query.offsets[matches.query_index].astype(np.int64)
    deltas = matches.ref_offset.astype(np.int64) - query_frames
    keys = (matches.session_id.astype(np.int64) << SESSION_SHIFT) | (deltas + DELTA_BIAS)
    active_bins = audible_bins(query.offsets, hop_s)
    segments: list[Segment] = []
    for key, hits in _alignment_groups(keys, cfg):
        session_id = key >> SESSION_SHIFT
        delta = (key & DELTA_MASK) - DELTA_BIAS
        segments.extend(
            _runs(session_id, delta, query_frames[hits], matches.query_index[hits], active_bins, cfg, hop_s)
        )
    kept: list[Segment] = []
    for segment in sorted(segments, key=lambda s: (-s.votes, s.q_start_frame)):
        if not any(_overlaps_too_much(segment, other) for other in kept):
            kept.append(segment)
    return sorted(kept, key=lambda s: (s.q_start_frame, s.q_end_frame))
