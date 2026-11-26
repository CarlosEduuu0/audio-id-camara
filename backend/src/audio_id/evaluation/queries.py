import json
import subprocess
import tempfile
import wave
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from audio_id.fingerprint.decode import decode_file
from audio_id.ingestion.catalog import AudioClient
from audio_id.metadata.models import Session
from audio_id.metadata.store import MetadataStore

EVENT_DESCRIPTION = "Plenário - Sessão Deliberativa"
CALIBRATION_SHARE = 0.3
END_MARGIN_S = 5
MIN_PART_GAP_S = 60
REMOVAL_WINDOW_S = 20
REMOVAL_MIN_KEPT_S = 5
OPUS_ARGS = ["-c:a", "libopus", "-b:a", "16k", "-ar", "16000", "-ac", "1", "-application", "voip"]


@dataclass(frozen=True)
class QueryPart:
    session_code: int
    source_start: datetime
    source_end: datetime


@dataclass(frozen=True)
class QuerySpec:
    query_id: str
    kind: str
    parts: list[QueryPart]
    cut_points_s: list[float]
    degradation: str | None
    split: str
    path: str


class _Sampler:
    def __init__(self, store: MetadataStore, rng: np.random.Generator):
        self.rng = rng
        self.pools = {split: store.list_sessions(split) for split in ("base", "holdout")}
        self.speaker_offsets = {
            session.id: [item.offset_s for item in store.list_transcript(session.id) if item.speaker]
            for pool in self.pools.values()
            for session in pool
        }

    def session(self, split: str) -> Session:
        pool = self.pools[split]
        return pool[int(self.rng.integers(len(pool)))]

    def part(self, session: Session, duration_s: int, taken: list[QueryPart]) -> QueryPart:
        offsets = self.speaker_offsets[session.id]
        for _ in range(1000):
            offset = int(offsets[int(self.rng.integers(len(offsets)))]) + int(self.rng.integers(30))
            if offset + duration_s > session.duration_s - END_MARGIN_S:
                continue
            start = session.started_at + timedelta(seconds=offset)
            if any(
                other.session_code == session.camara_code
                and abs((other.source_start - start).total_seconds()) < MIN_PART_GAP_S
                for other in taken
            ):
                continue
            return QueryPart(session.camara_code, start, start + timedelta(seconds=duration_s))
        raise ValueError(f"could not sample a {duration_s}s part from session {session.camara_code}")


def _splice(sampler: _Sampler, same_session: bool) -> tuple[list[QueryPart], list[float]]:
    count = int(sampler.rng.integers(2, 4))
    if same_session:
        sessions = [sampler.session("base")] * count
    else:
        sessions = [sampler.session("base") for _ in range(count)]
        while len({s.camara_code for s in sessions}) < 2:
            sessions[-1] = sampler.session("base")
    parts: list[QueryPart] = []
    for session in sessions:
        parts.append(sampler.part(session, int(sampler.rng.integers(4, 9)), parts))
    lengths = [(p.source_end - p.source_start).total_seconds() for p in parts]
    return parts, [float(c) for c in np.cumsum(lengths)[:-1]]


def _removal(sampler: _Sampler) -> tuple[list[QueryPart], list[float]]:
    window = sampler.part(sampler.session("base"), REMOVAL_WINDOW_S, [])
    removed = int(sampler.rng.integers(3, 7))
    kept = int(sampler.rng.integers(REMOVAL_MIN_KEPT_S, REMOVAL_WINDOW_S - removed - REMOVAL_MIN_KEPT_S + 1))
    first = QueryPart(window.session_code, window.source_start, window.source_start + timedelta(seconds=kept))
    second = QueryPart(window.session_code, first.source_end + timedelta(seconds=removed), window.source_end)
    return [first, second], [float(kept)]


def plan_queries(store: MetadataStore, rng: np.random.Generator, counts: dict[str, int]) -> list[QuerySpec]:
    sampler = _Sampler(store, rng)
    drafts: dict[str, list[tuple[list[QueryPart], list[float]]]] = {}
    for key, count in counts.items():
        for number in range(count):
            if key.startswith("contained_"):
                kind = "contained"
                draft = ([sampler.part(sampler.session("base"), int(key.rsplit("_", 1)[1]), [])], [])
            elif key == "not_found":
                kind = key
                duration = (5, 10, 20)[number % 3]
                draft = ([sampler.part(sampler.session("holdout"), duration, [])], [])
            elif key == "edited_splice":
                kind = key
                draft = _splice(sampler, same_session=number % 2 == 0)
            elif key == "edited_removal":
                kind = key
                draft = _removal(sampler)
            else:
                raise ValueError(f"unknown query kind {key}")
            drafts.setdefault(kind, []).append(draft)
    specs: list[QuerySpec] = []
    for kind, items in drafts.items():
        calibration = set(rng.permutation(len(items))[: round(CALIBRATION_SHARE * len(items))].tolist())
        for position, (parts, cuts) in enumerate(items):
            specs.append(
                QuerySpec(
                    query_id=f"{kind}-{position:03d}",
                    kind=kind,
                    parts=parts,
                    cut_points_s=cuts,
                    degradation=None,
                    split="calibration" if position in calibration else "test",
                    path="",
                )
            )
    return specs


def _download_part(client: AudioClient, code: int, start: datetime, end: datetime, work: Path, rate: int) -> np.ndarray:
    target = work / f"{code}_{start:%H%M%S}.mp3"
    client.download(client.request_audio_url(code, start, end, EVENT_DESCRIPTION), target)
    return decode_file(target, rate)


def _write_wav(path: Path, signal: np.ndarray, rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    samples = (np.clip(signal, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(samples.tobytes())


def materialize(spec: QuerySpec, client: AudioClient, out_dir: Path, sample_rate: int = 32000) -> QuerySpec:
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        if spec.kind == "edited_removal":
            first, second = spec.parts
            window = _download_part(
                client, first.session_code, first.source_start, second.source_end, work, sample_rate
            )
            head_end = int((first.source_end - first.source_start).total_seconds() * sample_rate)
            tail_start = int((second.source_start - first.source_start).total_seconds() * sample_rate)
            pieces = [window[:head_end], window[tail_start:]]
        else:
            pieces = [
                _download_part(client, p.session_code, p.source_start, p.source_end, work, sample_rate)
                for p in spec.parts
            ]
    cuts = [round(float(c) / sample_rate, 3) for c in np.cumsum([len(p) for p in pieces])[:-1]]
    path = Path(out_dir) / f"{spec.query_id}.wav"
    _write_wav(path, np.concatenate(pieces), sample_rate)
    return replace(spec, cut_points_s=cuts, path=str(path))


def degrade(src: Path, dst: Path, codec_args: list[str]) -> None:
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(src), *codec_args, str(dst),
    ]
    subprocess.run(command, check=True, capture_output=True)


def write_manifest(specs: list[QuerySpec], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(asdict(spec), default=datetime.isoformat, ensure_ascii=False) for spec in specs]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def read_manifest(path: Path) -> list[QuerySpec]:
    specs = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        raw = json.loads(line)
        raw["parts"] = [
            QueryPart(p["session_code"], datetime.fromisoformat(p["source_start"]), datetime.fromisoformat(p["source_end"]))
            for p in raw["parts"]
        ]
        specs.append(QuerySpec(**raw))
    return specs
