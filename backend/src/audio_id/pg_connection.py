import threading

import psycopg

from audio_id.index.base import IndexUnavailableError


class ReconnectingConnection:
    def __init__(self, url: str | None):
        if not url:
            raise ValueError("missing DATABASE_URL for the postgres backend")
        self._url = url
        self._conn: psycopg.Connection | None = None
        self._lock = threading.Lock()

    def get(self) -> psycopg.Connection:
        with self._lock:
            if self._conn is None or self._conn.closed or self._conn.broken:
                try:
                    self._conn = psycopg.connect(self._url, autocommit=True)
                except psycopg.OperationalError as error:
                    raise IndexUnavailableError("could not connect to the database") from error
            return self._conn


ConnectionSource = psycopg.Connection | ReconnectingConnection


def resolve(source: ConnectionSource) -> psycopg.Connection:
    return source.get() if isinstance(source, ReconnectingConnection) else source
