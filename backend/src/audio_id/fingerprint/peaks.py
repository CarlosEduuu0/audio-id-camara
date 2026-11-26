import numpy as np
from scipy.ndimage import maximum_filter

from audio_id.fingerprint.config import FingerprintConfig


def find_peaks(spec: np.ndarray, cfg: FingerprintConfig) -> np.ndarray:
    if spec.shape[1] == 0:
        return np.empty((0, 2), dtype=np.int64)
    size = (2 * cfg.peak_neighborhood_bins + 1, 2 * cfg.peak_neighborhood_frames + 1)
    local_max = maximum_filter(spec, size=size, mode="constant", cval=-np.inf)
    mask = (spec == local_max) & (spec >= cfg.min_peak_db)
    mask[: cfg.low_bin] = False
    mask[cfg.high_bin + 1 :] = False
    frames, bins = np.nonzero(mask.T)
    return np.column_stack((frames, bins)).astype(np.int64)
