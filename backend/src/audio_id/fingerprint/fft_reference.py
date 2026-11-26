import numpy as np


def naive_dft(x: np.ndarray) -> np.ndarray:
    values = np.asarray(x, dtype=np.complex128)
    n = len(values)
    k = np.arange(n)
    matrix = np.exp(-2j * np.pi * np.outer(k, k) / n)
    return matrix @ values


def _recursive_fft(values: np.ndarray) -> np.ndarray:
    n = len(values)
    if n == 1:
        return values
    even = _recursive_fft(values[0::2])
    odd = _recursive_fft(values[1::2])
    twiddled = np.exp(-2j * np.pi * np.arange(n // 2) / n) * odd
    return np.concatenate((even + twiddled, even - twiddled))


def fft_radix2(x: np.ndarray) -> np.ndarray:
    values = np.asarray(x, dtype=np.complex128)
    n = len(values)
    if n == 0 or n & (n - 1):
        raise ValueError("input length must be a power of two")
    return _recursive_fft(values)
