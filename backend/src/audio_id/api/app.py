from dataclasses import asdict

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from audio_id.api.schemas import CoverageOut, SessionOut, VerdictOut
from audio_id.api.settings import Settings
from audio_id.fingerprint.config import DEFAULT_CONFIG
from audio_id.fingerprint.decode import AudioDecodeError, decode_bytes
from audio_id.index.base import FingerprintIndex, IndexUnavailableError
from audio_id.matching.decision import SOURCE_NOTICE
from audio_id.metadata.store import MetadataStore
from audio_id.service import verify

CHUNK_BYTES = 1024 * 1024
FORM_OVERHEAD_BYTES = 64 * 1024
DECODE_MARGIN_S = 1.0
ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def _default_backends(settings: Settings) -> tuple[FingerprintIndex, MetadataStore]:
    if settings.index_backend == "postgres":
        from audio_id.index.postgres import PostgresIndex
        from audio_id.metadata.postgres_store import PostgresMetadataStore
        from audio_id.pg_connection import ReconnectingConnection

        connection = ReconnectingConnection(settings.database_url)
        return PostgresIndex(connection), PostgresMetadataStore(connection)
    from audio_id.index.memory import MemoryIndex
    from audio_id.metadata.sqlite_store import SqliteMetadataStore

    store = SqliteMetadataStore(settings.metadata_db)
    session_ids = [s.id for s in store.list_sessions("base")]
    index = MemoryIndex.from_directory(settings.fp_dir, session_ids)
    index.build()
    return index, store


async def _read_limited(upload: UploadFile, limit_bytes: int) -> bytes:
    chunks = []
    total = 0
    while chunk := await upload.read(CHUNK_BYTES):
        total += len(chunk)
        if total > limit_bytes:
            raise HTTPException(status_code=413, detail=f"file exceeds {limit_bytes // (1024 * 1024)} MB")
        chunks.append(chunk)
    return b"".join(chunks)


def create_app(
    settings: Settings, index: FingerprintIndex | None = None, store: MetadataStore | None = None
) -> FastAPI:
    if index is None or store is None:
        index, store = _default_backends(settings)
    app = FastAPI(title="Foi dito na Câmara?")
    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"])
    limit_bytes = settings.max_upload_mb * 1024 * 1024

    @app.post("/api/query", response_model=VerdictOut)
    async def query(request: Request, file: UploadFile = File(...)) -> VerdictOut:
        declared = int(request.headers.get("content-length") or 0)
        if declared > limit_bytes + FORM_OVERHEAD_BYTES:
            raise HTTPException(status_code=413, detail=f"file exceeds {settings.max_upload_mb} MB")
        data = await _read_limited(file, limit_bytes)
        try:
            signal = await run_in_threadpool(
                decode_bytes, data, DEFAULT_CONFIG.sample_rate, settings.max_query_s + DECODE_MARGIN_S
            )
        except AudioDecodeError:
            raise HTTPException(status_code=422, detail="could not decode audio")
        if len(signal) / DEFAULT_CONFIG.sample_rate > settings.max_query_s:
            raise HTTPException(status_code=413, detail=f"audio exceeds {settings.max_query_s:g} seconds")
        try:
            verdict = await run_in_threadpool(verify, signal, index, store)
        except IndexUnavailableError:
            raise HTTPException(status_code=503, detail="index backend unavailable")
        return VerdictOut(**asdict(verdict))

    @app.get("/api/coverage", response_model=CoverageOut)
    def coverage() -> CoverageOut:
        try:
            sessions = [store.get_session(session_id) for session_id in index.session_ids()]
        except IndexUnavailableError:
            raise HTTPException(status_code=503, detail="index backend unavailable")
        sessions = sorted((s for s in sessions if s is not None), key=lambda s: s.started_at)
        return CoverageOut(
            sessions=[
                SessionOut(
                    session_code=s.camara_code,
                    event_type=s.event_type,
                    started_at=s.started_at,
                    duration_s=s.duration_s,
                    transcript_url=s.transcript_url,
                )
                for s in sessions
            ],
            total_hours=round(sum(s.duration_s for s in sessions) / 3600, 4),
            source_notice=SOURCE_NOTICE,
        )

    return app
