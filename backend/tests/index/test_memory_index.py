import numpy as np

from audio_id.fingerprint.pipeline import Fingerprints
from audio_id.index.memory import DEFAULT_LOAD_FACTOR, MemoryIndex


def fingerprints(hashes, offsets) -> Fingerprints:
    return Fingerprints(np.array(hashes, dtype=np.uint32), np.array(offsets, dtype=np.uint32))


def match_list(matches) -> list[tuple[int, int, int]]:
    return sorted(zip(matches.query_index.tolist(), matches.session_id.tolist(), matches.ref_offset.tolist()))


def brute_force(sessions, queries) -> list[tuple[int, int, int]]:
    return sorted(
        (qi, session_id, offset)
        for qi, query in enumerate(queries.tolist())
        for session_id, fp in sessions
        for value, offset in zip(fp.hashes.tolist(), fp.offsets.tolist())
        if value == query
    )


def random_sessions(seed: int = 0):
    rng = np.random.default_rng(seed)
    return [
        (session_id, fingerprints(rng.integers(0, 500, 3000), rng.integers(0, 100000, 3000)))
        for session_id in (1, 2, 3)
    ]


def build(sessions) -> MemoryIndex:
    index = MemoryIndex()
    for session_id, fp in sessions:
        index.add(session_id, fp)
    return index


def test_lookup_finds_inserted():
    index = build([(1, fingerprints([10, 20, 30], [1, 2, 3])), (2, fingerprints([20, 40], [7, 8]))])
    matches = index.lookup(np.array([20, 99, 40], dtype=np.uint32))
    assert match_list(matches) == [(0, 1, 2), (0, 2, 7), (2, 2, 8)]
    assert matches.query_index.dtype == np.int64
    assert matches.session_id.dtype == np.uint32
    assert matches.ref_offset.dtype == np.uint32


def test_lookup_matches_brute_force():
    sessions = random_sessions()
    queries = np.random.default_rng(5).integers(0, 600, 400).astype(np.uint32)
    assert match_list(build(sessions).lookup(queries)) == brute_force(sessions, queries)


def test_lookup_absent_is_empty():
    index = build([(1, fingerprints([10], [1]))])
    assert len(index.lookup(np.array([11, 12], dtype=np.uint32)).query_index) == 0


def test_empty_index_and_empty_query():
    assert len(MemoryIndex().lookup(np.array([1], dtype=np.uint32)).query_index) == 0
    index = build([(1, fingerprints([10], [1]))])
    assert len(index.lookup(np.empty(0, dtype=np.uint32)).query_index) == 0
    assert index.last_candidates_examined == 0


def test_candidates_counter():
    index = build(random_sessions())
    matches = index.lookup(np.arange(100, dtype=np.uint32))
    assert index.last_candidates_examined >= len(matches.query_index) > 0
    assert index.last_candidates_examined < index.size() * 100


def test_add_after_lookup_rebuilds():
    index = build([(1, fingerprints([10], [1]))])
    index.lookup(np.array([10], dtype=np.uint32))
    index.add(2, fingerprints([10], [5]))
    assert index.size() == 2
    assert match_list(index.lookup(np.array([10], dtype=np.uint32))) == [(0, 1, 1), (0, 2, 5)]
    assert index.size() == 2
    assert index.session_ids() == [1, 2]


def test_lookup_order_independent_of_insertion():
    sessions = random_sessions()
    queries = np.arange(500, dtype=np.uint32)
    assert match_list(build(sessions).lookup(queries)) == match_list(build(sessions[::-1]).lookup(queries))


def test_nbytes_grows_with_size():
    small = build(random_sessions()[:1])
    large = build(random_sessions())
    small.build()
    large.build()
    assert large.nbytes() > small.nbytes() > small.size() * 10
    assert DEFAULT_LOAD_FACTOR == 4.0


def test_from_directory_subset(tmp_path):
    for session_id in (1, 2, 3):
        np.savez(
            tmp_path / f"{session_id}.npz",
            hashes=np.array([session_id], dtype=np.uint32),
            offsets=np.array([0], dtype=np.uint32),
        )
    assert MemoryIndex.from_directory(tmp_path, [1, 3]).session_ids() == [1, 3]
    assert MemoryIndex.from_directory(tmp_path).session_ids() == [1, 2, 3]
    assert MemoryIndex.from_directory(tmp_path).size() == 3
