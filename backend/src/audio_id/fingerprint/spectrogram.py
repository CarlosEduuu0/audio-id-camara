import numpy as np
from scipy.signal import get_window

from audio_id.fingerprint.config import FingerprintConfig

CHUNK_FRAMES = 4096


def log_spectrogram(signal: np.ndarray, cfg: FingerprintConfig) -> np.ndarray:
    n_bins = cfg.n_fft // 2 + 1
    if len(signal) < cfg.n_fft:
        return np.empty((n_bins, 0), dtype=np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(signal, cfg.n_fft)[:: cfg.hop_length]
    window = get_window(cfg.window, cfg.n_fft)
    spec = np.empty((n_bins, len(frames)), dtype=np.float32)
    for start in range(0, len(frames), CHUNK_FRAMES):
        chunk = frames[start : start + CHUNK_FRAMES] * window
        magnitude = np.abs(np.fft.rfft(chunk, axis=1))
        spec[:, start : start + len(chunk)] = (20 * np.log10(magnitude + 1e-10)).T
    return spec
