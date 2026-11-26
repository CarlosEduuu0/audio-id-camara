import numpy as np
import pytest

from audio_id.fingerprint.fft_reference import fft_radix2, naive_dft


@pytest.mark.parametrize("n", [1, 2, 8, 64, 1024])
def test_matches_numpy(n):
    rng = np.random.default_rng(n)
    x = rng.standard_normal(n) + 1j * rng.standard_normal(n)
    expected = np.fft.fft(x)
    np.testing.assert_allclose(fft_radix2(x), expected, atol=1e-8)
    np.testing.assert_allclose(naive_dft(x), expected, atol=1e-8)


def test_accepts_real_input():
    x = np.arange(16, dtype=np.float64)
    np.testing.assert_allclose(fft_radix2(x), np.fft.fft(x), atol=1e-8)


@pytest.mark.parametrize("n", [0, 12])
def test_rejects_non_power_of_two(n):
    with pytest.raises(ValueError):
        fft_radix2(np.zeros(n))
