import subprocess

import imageio_ffmpeg
import numpy as np
import pytest

from audio_id.fingerprint.decode import AudioDecodeError, decode_bytes, decode_file

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def make_audio(path, *codec_args):
    subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=1000:duration=3", *codec_args, str(path)],
        check=True,
    )
    return path


def has_encoder(name):
    output = subprocess.run([FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True, check=True).stdout
    return name in output


def test_decodes_mp3_to_mono_float(tmp_path):
    path = make_audio(tmp_path / "tone.mp3", "-ar", "32000", "-ac", "1", "-b:a", "48k")
    signal = decode_file(path, 8000)
    assert signal.dtype == np.float32
    assert signal.ndim == 1
    assert abs(len(signal) - 24000) <= 200
    assert np.abs(signal).max() <= 1.0
    spectrum = np.abs(np.fft.rfft(signal[:8000]))
    assert abs(int(np.argmax(spectrum)) - 1000) <= 2


def test_decodes_opus_and_stereo(tmp_path):
    stereo = make_audio(tmp_path / "stereo.wav", "-ac", "2", "-ar", "44100")
    paths = [stereo]
    if has_encoder("libopus"):
        paths.append(make_audio(tmp_path / "voice.ogg", "-c:a", "libopus", "-b:a", "16k"))
    for path in paths:
        signal = decode_file(path, 8000)
        assert signal.ndim == 1
        assert abs(len(signal) / 8000 - 3.0) <= 0.05
    if len(paths) == 1:
        pytest.skip("libopus unavailable")


def test_decode_bytes_matches_decode_file(tmp_path):
    path = make_audio(tmp_path / "tone.wav", "-ar", "16000", "-ac", "1")
    np.testing.assert_array_equal(decode_bytes(path.read_bytes(), 8000), decode_file(path, 8000))


def test_garbage_raises():
    with pytest.raises(AudioDecodeError):
        decode_bytes(b"not audio", 8000)


def test_decode_bytes_handles_m4a(tmp_path):
    path = make_audio(tmp_path / "voice.m4a", "-c:a", "aac", "-b:a", "64k", "-ar", "44100")
    signal = decode_bytes(path.read_bytes(), 8000)
    assert abs(len(signal) / 8000 - 3.0) <= 0.1


def test_decode_stops_at_max_duration(tmp_path):
    path = make_audio(tmp_path / "tone.wav", "-ar", "16000", "-ac", "1")
    samples = decode_bytes(path.read_bytes(), 8000, max_duration_s=1.0)
    assert abs(len(samples) - 8000) <= 80
