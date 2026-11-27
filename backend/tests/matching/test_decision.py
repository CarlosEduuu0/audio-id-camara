from datetime import datetime, timedelta

import numpy as np
import pytest

from audio_id.matching.decision import SOURCE_NOTICE, decide
from audio_id.matching.segmentation import MatchingConfig, Segment
from audio_id.metadata.models import Recording, Session, TranscriptItem
from audio_id.metadata.sqlite_store import SqliteMetadataStore

HOP_S = 0.016
CFG = MatchingConfig(delta_tolerance_frames=1, min_votes=5, max_gap_s=2.0, min_coverage=0.8, min_query_s=2.0)
START = datetime(2025, 6, 11, 14, 0, 0)


def frames(seconds: float) -> int:
    return round(seconds / HOP_S)


@pytest.fixture
def setup(tmp_path):
    store = SqliteMetadataStore(tmp_path / "metadata.sqlite")
    session_id = store.upsert_session(
        Session(
            camara_code=575679,
            event_type="Plenário - Sessão Deliberativa",
            location="Plenário da Câmara dos Deputados",
            started_at=START,
            duration_s=3600,
            transcript_url="https://example.invalid/roteiro",
        )
    )
    store.replace_transcript(
        session_id,
        [
            TranscriptItem(item_number=1, offset_s=0.0, speaker="Ana", qualification="Deputada", annotation=None, phase=None),
            TranscriptItem(item_number=2, offset_s=600.0, speaker="Bia", qualification="Deputada", annotation=None, phase=None),
        ],
    )
    return store, session_id


def segment(session_id: int, source_s: float, q_start_s: float, q_end_s: float, votes: int = 100) -> Segment:
    return Segment(session_id, frames(source_s) - frames(q_start_s), frames(q_start_s), frames(q_end_s), votes)


def run(store, segments, duration_s=10.0):
    return decide(segments, duration_s, CFG, HOP_S, store)


def test_short_query_is_not_found(setup):
    store, session_id = setup
    verdict = run(store, [segment(session_id, 700, 0.0, 1.4)], duration_s=1.5)
    assert (verdict.kind, verdict.reason, verdict.segments) == ("not_found", "insufficient_audio", [])


def test_no_segments_not_found(setup):
    store, _ = setup
    verdict = run(store, [])
    assert (verdict.kind, verdict.reason, verdict.coverage) == ("not_found", "no_alignment", 0.0)
    assert verdict.cut_points_s == []


def test_full_coverage_contained(setup):
    store, session_id = setup
    verdict = run(store, [segment(session_id, 700.0, 0.0, 9.9)])
    assert verdict.kind == "contained" and verdict.reason is None
    assert verdict.cut_points_s == []
    assert verdict.coverage == pytest.approx(0.99, abs=0.01)
    report = verdict.segments[0]
    assert report.speaker == "Bia"
    assert report.session_code == 575679
    assert report.source_start == START + timedelta(seconds=700)
    assert (report.source_end - report.source_start).total_seconds() == pytest.approx(9.9, abs=0.02)
    assert report.query_start_s == 0.0
    assert report.query_end_s == pytest.approx(9.9, abs=0.02)
    assert report.transcript_url == "https://example.invalid/roteiro"
    assert report.approximate is False
    assert report.votes == 100


def test_two_segments_edited_with_cut_point(setup):
    store, session_id = setup
    verdict = run(store, [segment(session_id, 100.0, 0.0, 4.8), segment(session_id, 900.0, 5.2, 10.0)])
    assert verdict.kind == "edited"
    assert verdict.cut_points_s == pytest.approx([5.0], abs=0.02)
    assert [r.speaker for r in verdict.segments] == ["Ana", "Bia"]


def test_partial_coverage_edited_reports_inner_edges(setup):
    store, session_id = setup
    verdict = run(store, [segment(session_id, 100.0, 3.0, 7.0)])
    assert verdict.kind == "edited"
    assert verdict.cut_points_s == pytest.approx([3.0, 7.0], abs=0.02)
    assert verdict.coverage == pytest.approx(0.4, abs=0.01)


def test_partial_coverage_ignores_edges_at_query_limits(setup):
    store, session_id = setup
    verdict = run(store, [segment(session_id, 100.0, 0.5, 6.0)])
    assert verdict.cut_points_s == pytest.approx([6.0], abs=0.02)


def test_overlapping_segments_do_not_inflate_coverage(setup):
    store, session_id = setup
    verdict = run(store, [segment(session_id, 100.0, 0.0, 4.0), segment(session_id, 900.0, 3.0, 5.0)])
    assert verdict.coverage == pytest.approx(0.5, abs=0.01)


def test_approximate_when_recording_duration_differs(setup):
    store, session_id = setup
    recording_id = store.add_recording(
        Recording(session_id=session_id, block_number=1, started_at=START, requested_duration_s=3600.0)
    )
    store.update_recording(recording_id, decoded_duration_s=3590.0, audio_path=None)
    assert run(store, [segment(session_id, 100.0, 0.0, 10.0)]).segments[0].approximate is True


def test_verdict_always_cites_source(setup):
    store, session_id = setup
    for segments in ([], [segment(session_id, 100.0, 0.0, 10.0)]):
        assert run(store, segments).source_notice == SOURCE_NOTICE == "Fonte: Câmara dos Deputados"


def test_quiet_unmatched_edge_is_reported_as_cut(setup):
    store, session_id = setup
    active = np.array([0, 5, 12, 20, 25, 30, 35, *range(40, 100)])
    verdict = decide([segment(session_id, 100.0, 4.0, 9.9)], 10.0, CFG, HOP_S, store, active)
    assert verdict.kind == "contained" or verdict.cut_points_s == pytest.approx([4.0], abs=0.02)
    mostly_quiet = decide([segment(session_id, 100.0, 4.0, 6.0)], 10.0, CFG, HOP_S, store, active)
    assert mostly_quiet.kind == "edited"
    assert mostly_quiet.cut_points_s[0] == pytest.approx(4.0, abs=0.02)


def test_mostly_silent_query_is_insufficient(setup):
    store, session_id = setup
    active = np.arange(5, dtype=np.int64)
    verdict = decide([segment(session_id, 700, 0.0, 1.0)], 10.0, CFG, HOP_S, store, active)
    assert (verdict.kind, verdict.reason) == ("not_found", "insufficient_audio")


def test_sparse_but_audible_query_is_decided(setup):
    store, session_id = setup
    active = np.arange(0, 50, 3, dtype=np.int64)
    verdict = decide([segment(session_id, 700, 0.0, 5.0)], 5.0, CFG, HOP_S, store, active)
    assert verdict.kind == "contained"
