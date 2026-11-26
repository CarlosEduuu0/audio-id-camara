from audio_id.fingerprint.config import DEFAULT_CONFIG as cfg


def usable_bins() -> int:
    low = int(-(-cfg.freq_min_hz // cfg.bin_hz))
    high = min(int(cfg.freq_max_hz // cfg.bin_hz), cfg.n_fft // 2)
    return high - low + 1


def test_hash_fits_32_bits():
    assert 2 * cfg.f_bits + cfg.dt_bits <= 32


def test_frequency_range_fits_bits():
    assert usable_bins() <= 2**cfg.f_bits
    assert cfg.low_bin == 7
    assert cfg.high_bin == 256


def test_target_dt_fits_bits():
    assert 0 < cfg.target_dt_min <= cfg.target_dt_max < 2**cfg.dt_bits


def test_hop_and_bin():
    assert cfg.hop_s == cfg.hop_length / cfg.sample_rate
    assert cfg.bin_hz == cfg.sample_rate / cfg.n_fft
    assert cfg.frames_per_second == cfg.sample_rate / cfg.hop_length


def test_adr_values():
    assert (cfg.sample_rate, cfg.n_fft, cfg.hop_length, cfg.window) == (8000, 512, 128, "hamming")
    assert (cfg.peak_neighborhood_bins, cfg.peak_neighborhood_frames, cfg.min_peak_db) == (7, 14, -20.0)
    assert (cfg.fan_out, cfg.f_bits, cfg.dt_bits) == (9, 8, 7)
