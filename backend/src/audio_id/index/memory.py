import math
from pathlib import Path

import numpy as np

from audio_id.fingerprint.pipeline import Fingerprints
from audio_id.index.base import Matches, empty_matches

DEFAULT_LOAD_FACTOR = 4.0
MULTIPLIER = np.uint64(2654435761)
KEY_BITS = 32


class MemoryIndex:
    def __init__(self, load_factor: float = DEFAULT_LOAD_FACTOR):
        self.load_factor = load_factor
        self.last_candidates_examined = 0
        self._pending: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        self._keys = np.empty(0, dtype=np.uint32)
        self._sessions = np.empty(0, dtype=np.uint16)
        self._offsets = np.empty(0, dtype=np.uint32)
        self._starts: np.ndarray | None = None
        self._bits = 1
        self._session_ids: set[int] = set()

    @classmethod
    def from_directory(
        cls, fp_dir: Path, session_ids: list[int] | None = None, load_factor: float = DEFAULT_LOAD_FACTOR
    ) -> "MemoryIndex":
        directory = Path(fp_dir)
        if session_ids is None:
            session_ids = sorted(int(path.stem) for path in directory.glob("*.npz"))
        index = cls(load_factor)
        for session_id in session_ids:
            with np.load(directory / f"{session_id}.npz") as data:
                index.add(session_id, Fingerprints(data["hashes"], data["offsets"]))
        return index

    def add(self, session_id: int, fp: Fingerprints) -> None:
        self._pending.append(
            (
                fp.hashes.astype(np.uint32),
                np.full(len(fp.hashes), session_id, dtype=np.uint16),
                fp.offsets.astype(np.uint32),
            )
        )
        self._session_ids.add(session_id)
        self._starts = None

    def size(self) -> int:
        return len(self._keys) + sum(len(keys) for keys, _, _ in self._pending)

    def session_ids(self) -> list[int]:
        return sorted(self._session_ids)

    def nbytes(self) -> int:
        arrays = [self._keys, self._sessions, self._offsets]
        if self._starts is not None:
            arrays.append(self._starts)
        return sum(a.nbytes for a in arrays)

    def _bucket(self, keys: np.ndarray) -> np.ndarray:
        mixed = (keys.astype(np.uint64) * MULTIPLIER) & np.uint64(0xFFFFFFFF)
        return (mixed >> np.uint64(KEY_BITS - self._bits)).astype(np.uint32)

    def build(self) -> None:
        if self._starts is not None:
            return
        chunks = [(self._keys, self._sessions, self._offsets), *self._pending]
        self._pending = []
        keys = np.concatenate([chunk[0] for chunk in chunks])
        sessions = np.concatenate([chunk[1] for chunk in chunks])
        offsets = np.concatenate([chunk[2] for chunk in chunks])
        del chunks
        self._bits = min(KEY_BITS, max(1, math.ceil(math.log2(max(len(keys), 1) / self.load_factor))))
        buckets = self._bucket(keys)
        order = np.argsort((buckets & 0xFFFF).astype(np.uint16), kind="stable")
        order = order[np.argsort((buckets[order] >> 16).astype(np.uint16), kind="stable")]
        self._keys = keys[order]
        self._sessions = sessions[order]
        self._offsets = offsets[order]
        starts = np.zeros(2**self._bits + 1, dtype=np.int64)
        np.cumsum(np.bincount(buckets, minlength=2**self._bits), out=starts[1:])
        self._starts = starts

    def lookup(self, hashes: np.ndarray) -> Matches:
        self.build()
        queries = np.asarray(hashes, dtype=np.uint32)
        if len(queries) == 0 or len(self._keys) == 0:
            self.last_candidates_examined = 0
            return empty_matches()
        buckets = self._bucket(queries).astype(np.int64)
        begins = self._starts[buckets]
        sizes = self._starts[buckets + 1] - begins
        total = int(sizes.sum())
        self.last_candidates_examined = total
        query_index = np.repeat(np.arange(len(queries), dtype=np.int64), sizes)
        positions = np.repeat(begins - (np.cumsum(sizes) - sizes), sizes) + np.arange(total)
        hit = self._keys[positions] == queries[query_index]
        positions = positions[hit]
        return Matches(
            query_index=query_index[hit],
            session_id=self._sessions[positions].astype(np.uint32),
            ref_offset=self._offsets[positions],
        )
