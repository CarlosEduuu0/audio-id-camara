import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from bs4 import BeautifulSoup, Tag

from audio_id.metadata.models import Session, TranscriptItem

PHASE_MARKER = "FASE DA SESSÃO:"
CODE_PATTERN = re.compile(r"txtCodigo=(\d+)")


@dataclass(frozen=True)
class EventRow:
    camara_code: int
    date: date
    description: str
    location: str
    time: time


@dataclass(frozen=True)
class ParsedTranscript:
    session: Session
    items: list[TranscriptItem]


def _text(node: Tag | None) -> str:
    if node is None:
        return ""
    return " ".join(node.get_text(" ", strip=True).split())


def parse_horario(value: str) -> datetime:
    year, month, day, hour, minute, second = (int(part) for part in value.split(","))
    return datetime(year, month, day, hour, minute, second)


def parse_event_list(html: str) -> list[EventRow]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="table-miolo")
    if table is None:
        return []
    rows: list[EventRow] = []
    for tr in table.find_all("tr"):
        link = tr.find("a", href=CODE_PATTERN)
        if link is None:
            continue
        cells = tr.find_all("td")
        rows.append(
            EventRow(
                camara_code=int(CODE_PATTERN.search(link["href"]).group(1)),
                date=datetime.strptime(_text(cells[1]), "%d/%m/%Y").date(),
                description=_text(link),
                location=_text(cells[3]),
                time=time.fromisoformat(_text(cells[4])),
            )
        )
    return rows


def is_plenary_deliberative(row: EventRow) -> bool:
    return row.description.startswith("Plenário - Sessão Deliberativa")


def _parse_header(soup: BeautifulSoup) -> tuple[str, str, datetime, datetime]:
    event_label = soup.find("strong", string=re.compile("Evento:"))
    event_type = _text(event_label.find_next("b"))
    start_header = soup.find("th", string=re.compile("Início"))
    values_row = start_header.find_parent("tr").find_next_sibling("tr")
    cells = [_text(td) for td in values_row.find_all("td")]
    location, day, start, end = cells[0], cells[1], cells[2], cells[3]
    started_at = datetime.strptime(f"{day} {start}", "%d/%m/%Y %H:%M:%S")
    ended_at = datetime.strptime(f"{day} {end}", "%d/%m/%Y %H:%M:%S")
    if ended_at < started_at:
        ended_at += timedelta(days=1)
    return event_type, location, started_at, ended_at


def _parse_item(marker: Tag, started_at: datetime, current_phase: str | None) -> tuple[TranscriptItem, str | None]:
    number = int(marker["item-roteiro"])
    offset_s = (parse_horario(marker["horario"]) - started_at).total_seconds()
    row = marker.find_parent("tr")
    spanning = row.find("td", attrs={"colspan": True})
    if spanning is not None:
        text = _text(spanning)
        if PHASE_MARKER in text:
            current_phase = text.split(PHASE_MARKER, 1)[1].strip(" *")
            annotation = None
        else:
            annotation = text or None
        item = TranscriptItem(
            item_number=number,
            offset_s=offset_s,
            speaker=None,
            qualification=None,
            annotation=annotation,
            phase=current_phase,
        )
        return item, current_phase
    cells = row.find_all("td")
    item = TranscriptItem(
        item_number=number,
        offset_s=offset_s,
        speaker=_text(cells[2]) or None,
        qualification=_text(cells[3]) or None,
        annotation=_text(cells[4]) or None if len(cells) > 4 else None,
        phase=current_phase,
    )
    return item, current_phase


def parse_transcript(html: str, camara_code: int, transcript_url: str) -> ParsedTranscript:
    soup = BeautifulSoup(html, "html.parser")
    event_type, location, started_at, ended_at = _parse_header(soup)
    session = Session(
        camara_code=camara_code,
        event_type=event_type,
        location=location,
        started_at=started_at,
        duration_s=int((ended_at - started_at).total_seconds()),
        transcript_url=transcript_url,
    )
    items: list[TranscriptItem] = []
    phase: str | None = None
    for marker in soup.find_all("input", attrs={"item-roteiro": True}):
        item, phase = _parse_item(marker, started_at, phase)
        items.append(item)
    return ParsedTranscript(session=session, items=items)
