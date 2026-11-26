import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.spectrogram import log_spectrogram


def tone(frequency: float, seconds: float) -> np.ndarray:
    t = np.arange(int(seconds * cfg.sample_rate)) / cfg.sample_rate
    return np.sin(2 * np.pi * frequency * t).astype(np.float32)


def test_shape():
    signal = tone(1000, 2.0)
    spec = log_spectrogram(signal, cfg)
    assert spec.shape == (cfg.n_fft // 2 + 1, 1 + (len(signal) - cfg.n_fft) // cfg.hop_length)
    assert spec.dtype == np.float32


def test_tone_peak_bin():
    spec = log_spectrogram(tone(1000, 2.0), cfg)
    assert abs(int(np.argmax(spec.mean(axis=1))) - round(1000 / cfg.bin_hz)) <= 1


def test_short_signal_has_no_frames():
    assert log_spectrogram(np.zeros(100, dtype=np.float32), cfg).shape == (cfg.n_fft // 2 + 1, 0)


def test_long_signal_matches_per_frame_fft():
    rng = np.random.default_rng(0)
    signal = rng.standard_normal(cfg.hop_length * 9000 + cfg.n_fft).astype(np.float32) * 0.1
    spec = log_spectrogram(signal, cfg)
    window = np.hamming(cfg.n_fft + 1)[:-1]
    for frame in (0, 4095, 4096, 9000):
        chunk = signal[frame * cfg.hop_length : frame * cfg.hop_length + cfg.n_fft]
        expected = 20 * np.log10(np.abs(np.fft.rfft(chunk * window)) + 1e-10)
        np.testing.assert_allclose(spec[:, frame], expected, atol=0.01)
