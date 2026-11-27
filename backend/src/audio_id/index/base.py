from dataclasses import dataclass
from typing import Protocol

import numpy as np

from audio_id.fingerprint.pipeline import Fingerprints


@dataclass(frozen=True)
class Matches:
    query_index: np.ndarray
    session_id: np.ndarray
    ref_offset: np.ndarray


def empty_matches() -> Matches:
    return Matches(np.empty(0, dtype=np.int64), np.empty(0, dtype=np.uint32), np.empty(0, dtype=np.uint32))


class FingerprintIndex(Protocol):
    last_candidates_examined: int

    def add(self, session_id: int, fp: Fingerprints) -> None: ...

    def lookup(self, hashes: np.ndarray) -> Matches: ...

    def size(self) -> int: ...

    def session_ids(self) -> list[int]: ...


class IndexUnavailableError(Exception):
    pass
