import tempfile
import time
from datetime import timedelta
from pathlib import Path

import numpy as np

from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.fingerprint.decode import decode_file
from audio_id.fingerprint.fft_reference import fft_radix2, naive_dft
from audio_id.fingerprint.pipeline import fingerprint_signal
from audio_id.ingestion.scraper import REQUEST_DELAY_S, CamaraClient, requests_http_get
from audio_id.metadata.sqlite_store import SqliteMetadataStore

from common import base_parser, environment, write_csv

EXPONENTS = range(4, 15)
NAIVE_MAX_EXPONENT = 12
REPETITIONS = 10
EXTRACTION_MINUTES = [1, 2, 4, 8, 16, 32]
MIN_TIMING_S = 0.02


def timed(function, argument) -> float:
    calls = 0
    started = time.perf_counter()
    while True:
        function(argument)
        calls += 1
        elapsed = time.perf_counter() - started
        if elapsed >= MIN_TIMING_S:
            return elapsed / calls


def run_fft() -> None:
    rng = np.random.default_rng(0)
    raw = []
    summary = []
    for exponent in EXPONENTS:
        n = 2**exponent
        signal = rng.standard_normal(n) + 1j * rng.standard_normal(n)
        reference = np.fft.fft(signal)
        algorithms = {"fft_radix2": fft_radix2, "numpy_fft": np.fft.fft}
        if exponent <= NAIVE_MAX_EXPONENT:
            algorithms["naive_dft"] = naive_dft
        for name, function in algorithms.items():
            times = []
            for repetition in range(1, REPETITIONS + 1):
                seconds = timed(function, signal)
                times.append(seconds)
                raw.append({"algorithm": name, "n": n, "repetition": repetition, "seconds": f"{seconds:.9f}"})
            summary.append(
                {
                    "algorithm": name,
                    "n": n,
                    "mean_s": f"{np.mean(times):.9f}",
                    "std_s": f"{np.std(times, ddof=1):.9f}",
                    "max_abs_error": f"{np.abs(function(signal) - reference).max():.3e}",
                    "environment": environment(),
                }
            )
            print(summary[-1]["algorithm"], n, summary[-1]["mean_s"])
    write_csv("fft_raw.csv", raw)
    write_csv("fft_summary.csv", summary)


def run_extraction(db: str) -> None:
    store = SqliteMetadataStore(Path(db))
    session = max(store.list_sessions("base"), key=lambda s: s.duration_s)
    client = CamaraClient(requests_http_get(), delay_s=REQUEST_DELAY_S)
    start = session.started_at + timedelta(minutes=10)
    longest = max(EXTRACTION_MINUTES)
    pieces = []
    with tempfile.TemporaryDirectory() as directory:
        for block in range(longest // 8):
            begin = start + timedelta(minutes=8 * block)
            url = client.request_audio_url(
                session.camara_code, begin, begin + timedelta(minutes=8), session.event_type
            )
            path = Path(directory) / f"{block}.mp3"
            client.download(url, path)
            pieces.append(decode_file(path, DEFAULT_CONFIG.sample_rate))
    audio = np.concatenate(pieces)
    raw = []
    summary = []
    for minutes in EXTRACTION_MINUTES:
        signal = audio[: minutes * 60 * DEFAULT_CONFIG.sample_rate]
        duration_s = len(signal) / DEFAULT_CONFIG.sample_rate
        times = []
        for repetition in range(1, REPETITIONS + 1):
            started = time.perf_counter()
            result = fingerprint_signal(signal)
            seconds = time.perf_counter() - started
            times.append(seconds)
            raw.append({"minutes": minutes, "repetition": repetition, "seconds": f"{seconds:.6f}"})
        summary.append(
            {
                "minutes": minutes,
                "audio_s": round(duration_s, 2),
                "frames": 1 + (len(signal) - DEFAULT_CONFIG.n_fft) // DEFAULT_CONFIG.hop_length,
                "hashes": len(result.hashes),
                "mean_s": f"{np.mean(times):.6f}",
                "std_s": f"{np.std(times, ddof=1):.6f}",
                "environment": environment(),
            }
        )
        print(summary[-1])
    write_csv("extraction_raw.csv", raw)
    write_csv("extraction_summary.csv", summary)


def main() -> None:
    parser = base_parser()
    parser.add_argument("--only", choices=["fft", "extraction", "all"], default="all")
    args = parser.parse_args()
    if args.only in ("fft", "all"):
        run_fft()
    if args.only in ("extraction", "all"):
        run_extraction(args.db)


if __name__ == "__main__":
    main()
