from dataclasses import dataclass

import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG, FingerprintConfig
from audio_id.fingerprint.hashing import generate_hashes
from audio_id.fingerprint.peaks import find_peaks
from audio_id.fingerprint.spectrogram import log_spectrogram


@dataclass(frozen=True)
class Fingerprints:
    hashes: np.ndarray
    offsets: np.ndarray


def fingerprint_signal(signal: np.ndarray, cfg: FingerprintConfig = DEFAULT_CONFIG) -> Fingerprints:
    peaks = find_peaks(log_spectrogram(signal, cfg), cfg)
    hashes, offsets = generate_hashes(peaks, cfg)
    return Fingerprints(hashes=hashes, offsets=offsets)
