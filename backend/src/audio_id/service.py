import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG, FingerprintConfig
from audio_id.fingerprint.pipeline import fingerprint_signal
from audio_id.index.base import FingerprintIndex
from audio_id.matching.decision import Verdict, decide
from audio_id.matching.segmentation import DEFAULT_MATCHING, MatchingConfig, audible_bins, segment_matches
from audio_id.metadata.store import MetadataStore


def verify(
    audio: np.ndarray,
    index: FingerprintIndex,
    store: MetadataStore,
    fp_cfg: FingerprintConfig = DEFAULT_CONFIG,
    m_cfg: MatchingConfig = DEFAULT_MATCHING,
) -> Verdict:
    duration_s = len(audio) / fp_cfg.sample_rate
    if duration_s < m_cfg.min_query_s:
        return decide([], duration_s, m_cfg, fp_cfg.hop_s, store)
    query = fingerprint_signal(audio, fp_cfg)
    segments = segment_matches(query, index.lookup(query.hashes), m_cfg, fp_cfg.hop_s)
    return decide(segments, duration_s, m_cfg, fp_cfg.hop_s, store, audible_bins(query.offsets, fp_cfg.hop_s))
