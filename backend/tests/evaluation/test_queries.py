import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pytest

from audio_id.evaluation.queries import (
    OPUS_ARGS,
    QueryPart,
    QuerySpec,
    degrade,
    materialize,
    plan_queries,
    read_manifest,
    write_manifest,
)
from audio_id.fingerprint.decode import decode_file
from audio_id.metadata.models import Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
COUNTS = {
    "contained_5": 10,
    "contained_10": 10,
    "contained_20": 10,
    "edited_splice": 20,
    "edited_removal": 10,
    "not_found": 20,
}


class SineClient:
    def __init__(self, work: Path):
        self.work = work
        self.requests: list[tuple[int, datetime, datetime]] = []

    def request_audio_url(self, code, start, end, description):
        self.requests.append((code, start, end))
        return f"{(end - start).total_seconds()}"

    def download(self, url, dest):
        subprocess.run(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
             f"sine=frequency=700:duration={float(url)}:sample_rate=32000", "-f", "wav", str(dest)],
            check=True,
        )


@pytest.fixture
def store(tmp_path):
    store = SqliteMetadataStore(tmp_path / "metadata.sqlite")
    for code, split in [(1, "base"), (2, "base"), (3, "holdout")]:
        session_id = store.upsert_session(
            Session(
                camara_code=code,
                event_type="Plenário - Sessão Deliberativa",
                location="Plenário",
                started_at=datetime(2025, 6, code, 14),
                duration_s=3600,
                transcript_url="x",
            )
        )
        store.set_split(session_id, split)
        store.replace_transcript(
            session_id,
            [
                TranscriptItem(
                    item_number=n + 1, offset_s=n * 100.0, speaker=f"S{n}", qualification=None, annotation=None, phase=None
                )
                for n in range(36)
            ],
        )
    return store


@pytest.fixture
def specs(store):
    return plan_queries(store, np.random.default_rng(42), COUNTS)


def by_kind(specs, kind):
    return [s for s in specs if s.kind == kind]


def test_plan_counts_and_split(specs):
    assert len(by_kind(specs, "contained")) == 30
    assert len(by_kind(specs, "edited_splice")) == 20
    assert len(by_kind(specs, "edited_removal")) == 10
    assert len(by_kind(specs, "not_found")) == 20
    assert len({s.query_id for s in specs}) == len(specs) == 80
    for kind, total in [("contained", 30), ("edited_splice", 20), ("edited_removal", 10), ("not_found", 20)]:
        calibration = sum(s.split == "calibration" for s in by_kind(specs, kind))
        assert calibration == round(0.3 * total)
    assert all(s.degradation is None for s in specs)


def test_positive_queries_use_base_and_not_found_uses_holdout(specs):
    for spec in specs:
        codes = {part.session_code for part in spec.parts}
        if spec.kind == "not_found":
            assert codes == {3}
        else:
            assert codes <= {1, 2}


def test_parts_stay_inside_the_session(specs):
    for spec in specs:
        for part in spec.parts:
            started = datetime(2025, 6, part.session_code, 14)
            assert part.source_start >= started
            assert part.source_end <= started + timedelta(seconds=3600 - 5)
            assert part.source_end > part.source_start


def test_splice_structure(specs):
    splices = by_kind(specs, "edited_splice")
    same = [s for s in splices if len({p.session_code for p in s.parts}) == 1]
    assert len(same) == 10
    for spec in splices:
        assert len(spec.parts) in (2, 3)
        assert all(4 <= (p.source_end - p.source_start).total_seconds() <= 8 for p in spec.parts)
        assert len(spec.cut_points_s) == len(spec.parts) - 1
    for spec in same:
        starts = sorted(p.source_start for p in spec.parts)
        assert all((b - a).total_seconds() >= 60 for a, b in zip(starts, starts[1:]))


def test_removal_shorter_than_window(specs):
    for spec in by_kind(specs, "edited_removal"):
        first, second = spec.parts
        kept = sum((p.source_end - p.source_start).total_seconds() for p in spec.parts)
        removed = (second.source_start - first.source_end).total_seconds()
        assert 3 <= removed <= 6
        assert kept == 20 - removed
        assert (first.source_end - first.source_start).total_seconds() >= 5
        assert (second.source_end - second.source_start).total_seconds() >= 5
        assert spec.cut_points_s == [(first.source_end - first.source_start).total_seconds()]


def test_materialize_splice_cut_points(tmp_path):
    start = datetime(2025, 6, 1, 14)
    spec = QuerySpec(
        query_id="q1",
        kind="edited_splice",
        parts=[
            QueryPart(1, start, start + timedelta(seconds=5)),
            QueryPart(1, start + timedelta(seconds=100), start + timedelta(seconds=106)),
        ],
        cut_points_s=[5.0],
        degradation=None,
        split="test",
        path="",
    )
    client = SineClient(tmp_path)
    result = materialize(spec, client, tmp_path / "queries")
    assert result.cut_points_s == [5.0]
    assert Path(result.path).exists()
    assert abs(len(decode_file(Path(result.path), 8000)) / 8000 - 11.0) < 0.05
    assert len(client.requests) == 2


def test_materialize_removal_requests_one_window(tmp_path):
    start = datetime(2025, 6, 1, 14)
    spec = QuerySpec(
        query_id="r1",
        kind="edited_removal",
        parts=[
            QueryPart(1, start, start + timedelta(seconds=8)),
            QueryPart(1, start + timedelta(seconds=12), start + timedelta(seconds=20)),
        ],
        cut_points_s=[8.0],
        degradation=None,
        split="test",
        path="",
    )
    client = SineClient(tmp_path)
    result = materialize(spec, client, tmp_path / "queries")
    assert client.requests == [(1, start, start + timedelta(seconds=20))]
    assert abs(len(decode_file(Path(result.path), 8000)) / 8000 - 16.0) < 0.05
    assert result.cut_points_s == [8.0]


def test_degrade_creates_opus_file(tmp_path):
    source = tmp_path / "a.wav"
    SineClient(tmp_path).download("3", source)
    target = tmp_path / "a.ogg"
    degrade(source, target, OPUS_ARGS)
    assert target.stat().st_size < source.stat().st_size / 5
    assert abs(len(decode_file(target, 8000)) / 8000 - 3.0) < 0.1


def test_manifest_roundtrip(specs, tmp_path):
    path = tmp_path / "manifest.jsonl"
    write_manifest(specs, path)
    assert read_manifest(path) == specs
