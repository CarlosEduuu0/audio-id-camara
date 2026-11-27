import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    index_backend: Literal["memory", "postgres"]
    database_url: str | None
    fp_dir: Path
    metadata_db: Path
    max_upload_mb: int
    max_query_s: float

    @classmethod
    def from_env(cls) -> "Settings":
        backend = os.environ.get("INDEX_BACKEND", "memory")
        if backend not in ("memory", "postgres"):
            raise ValueError(f"unknown INDEX_BACKEND {backend}")
        return cls(
            index_backend=backend,
            database_url=os.environ.get("DATABASE_URL") or None,
            fp_dir=Path(os.environ.get("FP_DIR", "data/fingerprints")),
            metadata_db=Path(os.environ.get("METADATA_DB", "data/metadata.sqlite")),
            max_upload_mb=int(os.environ.get("MAX_UPLOAD_MB", "20")),
            max_query_s=float(os.environ.get("MAX_QUERY_S", "120")),
        )
