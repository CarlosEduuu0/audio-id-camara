import re
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

import requests

from audio_id.ingestion.transcript_parser import EventRow, ParsedTranscript, parse_event_list, parse_transcript

BASE_URL = "https://imagem.camara.leg.br/internet/audio/"
REQUEST_DELAY_S = 2.0
USER_AGENT = "audio-id-camara/0.1 (academic research)"
MAX_BLOCK_SPAN = timedelta(hours=2, minutes=50)
MP3_LINK = re.compile(r"""href=["']([^"']+\.mp3)["']""", re.IGNORECASE)

DEFAULT_RETRIES = 3

HttpGet = Callable[[str, dict[str, str] | None], bytes]


class TransientHttpError(Exception):
    pass


def requests_http_get(timeout_s: float = 300) -> HttpGet:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    def get(url: str, params: dict[str, str] | None) -> bytes:
        try:
            response = session.get(url, params=params, timeout=timeout_s)
        except (
            requests.Timeout,
            requests.ConnectionError,
            requests.exceptions.ChunkedEncodingError,
            requests.exceptions.ContentDecodingError,
        ) as error:
            raise TransientHttpError(str(error)) from error
        if response.status_code >= 500 or response.status_code == 429:
            raise TransientHttpError(f"{response.status_code} for {response.url}")
        response.raise_for_status()
        return response.content

    return get


def format_horario(moment: datetime) -> str:
    return f"{moment.year},{moment.month},{moment.day},{moment.hour},{moment.minute},{moment.second}"


def plan_blocks(times: list[datetime], max_span: timedelta = MAX_BLOCK_SPAN) -> list[tuple[datetime, datetime]]:
    ordered = sorted(times)
    blocks: list[tuple[datetime, datetime]] = []
    i = 0
    while i < len(ordered) - 1:
        j = i
        while j + 1 < len(ordered) and ordered[j + 1] - ordered[i] <= max_span:
            j += 1
        if j == i:
            begin = ordered[i]
            while ordered[i + 1] - begin > max_span:
                blocks.append((begin, begin + max_span))
                begin += max_span
            blocks.append((begin, ordered[i + 1]))
            j = i + 1
        else:
            blocks.append((ordered[i], ordered[j]))
        i = j
    return blocks


class CamaraClient:
    def __init__(
        self,
        http: HttpGet,
        delay_s: float,
        sleep: Callable[[float], None] = time.sleep,
        retries: int = DEFAULT_RETRIES,
    ):
        self._http = http
        self._delay_s = delay_s
        self._sleep = sleep
        self._retries = retries
        self._has_requested = False

    def _get(self, url: str, params: dict[str, str] | None = None) -> bytes:
        if self._has_requested:
            self._sleep(self._delay_s)
        self._has_requested = True
        for attempt in range(self._retries + 1):
            try:
                return self._http(url, params)
            except TransientHttpError:
                if attempt == self._retries:
                    raise
                self._sleep(self._delay_s * (attempt + 1))
        raise AssertionError("unreachable")

    def list_events(self, start: date, end: date) -> list[EventRow]:
        body = self._get(
            urljoin(BASE_URL, "default.asp"),
            {
                "ACAO": "",
                "txtDt1": start.strftime("%d/%m/%Y"),
                "txtDt2": end.strftime("%d/%m/%Y"),
                "txtPalavraChave": "",
                "Enviar": "Pesquisa",
            },
        )
        return parse_event_list(body.decode("utf-8"))

    def fetch_transcript(self, code: int) -> ParsedTranscript:
        body = self._get(urljoin(BASE_URL, "Resultado.asp"), {"txtCodigo": str(code)})
        transcript_url = urljoin(BASE_URL, f"Resultado.asp?txtCodigo={code}")
        return parse_transcript(body.decode("utf-8"), code, transcript_url)

    def request_audio_url(self, code: int, start: datetime, end: datetime, description: str) -> str:
        page_url = urljoin(BASE_URL, "copiaaudio.asp")
        body = self._get(
            page_url,
            {
                "codGravacao": str(code),
                "hrInicio": format_horario(start),
                "hrFim": format_horario(end),
                "descEvento": description[:50],
            },
        )
        match = MP3_LINK.search(body.decode("utf-8", errors="replace"))
        if match is None:
            raise RuntimeError(f"audio link not found for session {code} from {start} to {end}")
        return urljoin(page_url, match.group(1))

    def download(self, url: str, dest: Path) -> None:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        partial = dest.with_suffix(".part")
        partial.write_bytes(self._get(url))
        partial.replace(dest)
