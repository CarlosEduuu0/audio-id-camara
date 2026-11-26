import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.peaks import find_peaks
from audio_id.fingerprint.spectrogram import log_spectrogram


def tones(*frequencies, seconds: float = 3.0) -> np.ndarray:
    t = np.arange(int(seconds * cfg.sample_rate)) / cfg.sample_rate
    return sum(0.4 * np.sin(2 * np.pi * f * t) for f in frequencies).astype(np.float32)


def noise(seconds: float = 3.0) -> np.ndarray:
    rng = np.random.default_rng(1)
    return (0.1 * rng.standard_normal(int(seconds * cfg.sample_rate))).astype(np.float32)


def test_two_tones_produce_peaks_at_their_bins():
    peaks = find_peaks(log_spectrogram(tones(500, 1500), cfg), cfg)
    bins = set(peaks[:, 1].tolist())
    for frequency in (500, 1500):
        expected = round(frequency / cfg.bin_hz)
        assert any(abs(b - expected) <= 1 for b in bins)


def test_silence_has_no_peaks():
    peaks = find_peaks(log_spectrogram(np.zeros(cfg.sample_rate, dtype=np.float32), cfg), cfg)
    assert peaks.shape == (0, 2)
    assert peaks.dtype == np.int64


def test_peaks_sorted_by_frame_then_bin():
    peaks = find_peaks(log_spectrogram(noise(), cfg), cfg)
    assert len(peaks) > 10
    assert peaks.tolist() == sorted(peaks.tolist())


def test_peaks_respect_frequency_range():
    peaks = find_peaks(log_spectrogram(tones(40, 1000) + noise(), cfg), cfg)
    assert peaks[:, 1].min() >= cfg.low_bin
    assert peaks[:, 1].max() <= cfg.high_bin


def test_peaks_are_local_maxima():
    spec = log_spectrogram(noise(), cfg)
    for frame, frequency in find_peaks(spec, cfg)[:20]:
        low_f, low_t = max(frequency - cfg.peak_neighborhood_bins, 0), max(frame - cfg.peak_neighborhood_frames, 0)
        region = spec[low_f : frequency + cfg.peak_neighborhood_bins + 1, low_t : frame + cfg.peak_neighborhood_frames + 1]
        assert spec[frequency, frame] == region.max()
        assert spec[frequency, frame] >= cfg.min_peak_db


def test_empty_spectrogram():
    assert find_peaks(np.empty((cfg.n_fft // 2 + 1, 0), dtype=np.float32), cfg).shape == (0, 2)
