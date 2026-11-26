import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg
from audio_id.fingerprint.hashing import generate_hashes, pack_hash, unpack_hash
from audio_id.fingerprint.pipeline import fingerprint_signal


def pink_noise(seconds: float, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * cfg.sample_rate)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum /= np.sqrt(np.arange(len(spectrum)) + 1)
    signal = np.fft.irfft(spectrum, n)
    return (0.5 * signal / np.abs(signal).max()).astype(np.float32)


def random_peaks(count: int = 400, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    frames = rng.integers(0, 300, count)
    bins = rng.integers(cfg.low_bin, cfg.high_bin + 1, count)
    return np.array(sorted(set(zip(frames.tolist(), bins.tolist()))), dtype=np.int64)


def reference_pairs(peaks: np.ndarray) -> list[tuple[int, int, int, int]]:
    expected = []
    for i, (t1, f1) in enumerate(peaks.tolist()):
        used = 0
        for t2, f2 in peaks[i + 1 :].tolist():
            if used == cfg.fan_out or t2 - t1 > cfg.target_dt_max:
                break
            if t2 - t1 >= cfg.target_dt_min and abs(f2 - f1) <= cfg.target_df_max:
                expected.append((t1, f1 - cfg.low_bin, f2 - cfg.low_bin, t2 - t1))
                used += 1
    return sorted(expected)


def test_pack_unpack_roundtrip():
    top_f, top_dt = 2**cfg.f_bits - 1, 2**cfg.dt_bits - 1
    f1 = np.array([0, top_f, 0, top_f, 17])
    f2 = np.array([0, top_f, top_f, 0, 200])
    dt = np.array([0, top_dt, 1, top_dt, 33])
    packed = pack_hash(f1, f2, dt, cfg)
    assert packed.dtype == np.uint32
    for original, restored in zip((f1, f2, dt), unpack_hash(packed, cfg)):
        np.testing.assert_array_equal(original, restored)


def test_matches_reference_pairing():
    peaks = random_peaks()
    hashes, anchors = generate_hashes(peaks, cfg)
    f1, f2, dt = unpack_hash(hashes, cfg)
    actual = sorted(zip(anchors.tolist(), f1.tolist(), f2.tolist(), dt.tolist()))
    assert actual == reference_pairs(peaks)


def test_fan_out_bound():
    peaks = random_peaks()
    hashes, anchors = generate_hashes(peaks, cfg)
    assert len(hashes) <= cfg.fan_out * len(peaks)
    assert anchors.dtype == np.uint32
    assert len(anchors) == len(hashes)


def test_no_peaks_no_hashes():
    hashes, anchors = generate_hashes(np.empty((0, 2), dtype=np.int64), cfg)
    assert len(hashes) == len(anchors) == 0


def test_time_shift_invariance():
    peaks = random_peaks()
    hashes, anchors = generate_hashes(peaks, cfg)
    shifted_hashes, shifted_anchors = generate_hashes(peaks + np.array([37, 0]), cfg)
    np.testing.assert_array_equal(hashes, shifted_hashes)
    np.testing.assert_array_equal(anchors + 37, shifted_anchors)


def test_fingerprint_is_deterministic():
    signal = pink_noise(5)
    first, second = fingerprint_signal(signal), fingerprint_signal(signal)
    np.testing.assert_array_equal(first.hashes, second.hashes)
    np.testing.assert_array_equal(first.offsets, second.offsets)


def aligned_share(signal: np.ndarray, start_sample: int) -> tuple[float, int]:
    excerpt = signal[start_sample : start_sample + 10 * cfg.sample_rate]
    source, query = fingerprint_signal(signal), fingerprint_signal(excerpt)
    positions: dict[int, set[int]] = {}
    for value, offset in zip(source.hashes.tolist(), source.offsets.tolist()):
        positions.setdefault(value, set()).add(offset)
    expected = start_sample // cfg.hop_length
    aligned = sum(
        any(expected + offset + jitter in positions.get(value, ()) for jitter in (-1, 0, 1, 2))
        for value, offset in zip(query.hashes.tolist(), query.offsets.tolist())
    )
    return aligned / len(query.hashes), aligned


def test_frame_aligned_excerpt_keeps_almost_all_hashes():
    share, _ = aligned_share(pink_noise(30), 400 * cfg.hop_length)
    assert share >= 0.9


def test_misaligned_excerpt_still_has_many_aligned_hashes():
    share, aligned = aligned_share(pink_noise(30), 400 * cfg.hop_length + cfg.hop_length // 2)
    assert share >= 0.1
    assert aligned >= 100
