import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg
import numpy as np


class AudioDecodeError(Exception):
    pass


def decode_file(path: Path, sample_rate: int, max_duration_s: float | None = None) -> np.ndarray:
    limit = [] if max_duration_s is None else ["-t", f"{max_duration_s:g}"]
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-i",
        str(path),
        *limit,
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "f32le",
        "-",
    ]
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0 or len(result.stdout) < 4:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise AudioDecodeError(f"could not decode audio: {message or 'empty output'}")
    samples = np.frombuffer(result.stdout, dtype="<f4", count=len(result.stdout) // 4)
    return np.clip(samples, -1.0, 1.0).astype(np.float32)


def decode_bytes(data: bytes, sample_rate: int, max_duration_s: float | None = None) -> np.ndarray:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "upload.bin"
        path.write_bytes(data)
        return decode_file(path, sample_rate, max_duration_s)
