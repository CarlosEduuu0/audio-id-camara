import math
from dataclasses import dataclass


@dataclass(frozen=True)
class FingerprintConfig:
    sample_rate: int = 8000
    n_fft: int = 512
    hop_length: int = 128
    window: str = "hamming"
    freq_min_hz: float = 100.0
    freq_max_hz: float = 4000.0
    peak_neighborhood_bins: int = 7
    peak_neighborhood_frames: int = 14
    min_peak_db: float = -20.0
    fan_out: int = 9
    target_dt_min: int = 1
    target_dt_max: int = 127
    target_df_max: int = 63
    f_bits: int = 8
    dt_bits: int = 7

    @property
    def hop_s(self) -> float:
        return self.hop_length / self.sample_rate

    @property
    def bin_hz(self) -> float:
        return self.sample_rate / self.n_fft

    @property
    def frames_per_second(self) -> float:
        return self.sample_rate / self.hop_length

    @property
    def low_bin(self) -> int:
        return math.ceil(self.freq_min_hz / self.bin_hz)

    @property
    def high_bin(self) -> int:
        return min(int(self.freq_max_hz // self.bin_hz), self.n_fft // 2)


DEFAULT_CONFIG = FingerprintConfig()
