"""Reads calendar files (.ics, RFC 5545) for closed days. Only names and days are used; nothing in a file is trusted."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .errors import AppError

MOST = 500
_LINE = re.compile(r"^(?P<name>[A-Za-z0-9-]+)(?P<more>(?:;[^:\"]*(?:\"[^\"]*\"[^:\"]*)*)?):(?P<value>.*)$")


@dataclass(frozen=True)
class Event:
    name: str
    first_day: date
    last_day: date


def _text(value: str) -> str:
    found = re.sub(r"\\([nN,;\\])", lambda m: " " if m[1] in "nN" else m[1], value)
    return re.sub(r"[\x00-\x1f\x7f]+", " ", found).strip()[:100]


def _moment(value: str, zone: ZoneInfo) -> datetime | date:
    """A day, or a time. Times in UTC (with a Z) become local; others are already local times of the calendar."""
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date()
    if re.fullmatch(r"\d{8}T\d{6}Z", value):
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(zone)
    return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=zone)


def _days(start: str, end: str | None, duration: str | None, zone: ZoneInfo) -> tuple[date, date]:
    first = _moment(start, zone)
    if end:
        last = _moment(end, zone)
    elif duration and (found := re.fullmatch(r"P(?:(\d{1,3})W)?(?:(\d{1,3})D)?(?:T.*)?", duration)):
        last = first + timedelta(weeks=int(found[1] or 0), days=int(found[2] or 0))
    else:
        last = first + timedelta(days=1) if not isinstance(first, datetime) else first
    # The end is not part of the event: a day off on the 3rd ends at the start of the 4th.
    if isinstance(last, datetime):
        last = last - timedelta(seconds=1)
        last_day = last.date()
    else:
        last_day = last - timedelta(days=1)
    first_day = first.date() if isinstance(first, datetime) else first
    return first_day, max(first_day, last_day)


def _again(first: date, today: date) -> date:
    """The next time of something that is every year. 29 February becomes the 28th."""
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            day = first.replace(year=year)
        except ValueError:
            day = date(year, 2, 28)
        if day >= today - timedelta(days=60):
            return max(day, first)
    return first


def read(content: bytes, zone: str, today: date) -> list[Event]:
    """Events that are not over yet, in order. Yearly ones get their next day."""
    try:
        lines = re.sub(r"\r?\n[ \t]", "", content.decode("utf-8-sig")).splitlines()
    except UnicodeDecodeError:
        raise AppError("calendar_unreadable") from None
    if not any(line.strip().upper() == "BEGIN:VCALENDAR" for line in lines[:5]):
        raise AppError("calendar_unreadable")
    found: set[tuple[str, date, date]] = set()
    event: dict[str, str] | None = None
    inner = 0  # an alarm inside an event has a text of its own
    for line in lines:
        part = _LINE.match(line.strip())
        if part is None:
            continue
        name, value = part["name"].upper(), part["value"].strip()
        if name == "BEGIN":
            if value.upper() == "VEVENT":
                event, inner = {}, 0
            elif event is not None:
                inner += 1
        elif name == "END" and value.upper() != "VEVENT":
            inner = max(inner - 1, 0)
        elif name == "END":
            if event and "DTSTART" in event and event.get("STATUS", "").upper() != "CANCELLED":
                try:
                    first, last = _days(event["DTSTART"], event.get("DTEND"), event.get("DURATION"), ZoneInfo(zone))
                    if "FREQ=YEARLY" in event.get("RRULE", "").upper():
                        moved = _again(first, today)
                        first, last = moved, moved + (last - first)
                    if last >= today and last - first <= timedelta(days=366):
                        found.add((_text(event.get("SUMMARY", "")) or "-", first, last))
                except ValueError, OverflowError:
                    pass  # one broken event does not spoil the file
            event = None
        elif event is not None and not inner and name in {"DTSTART", "DTEND", "DURATION", "RRULE", "SUMMARY", "STATUS"}:
            event.setdefault(name, value)
        if len(found) > MOST:
            raise AppError("calendar_too_large", count=MOST)
    if not found:
        raise AppError("calendar_empty")
    return [Event(*e) for e in sorted(found, key=lambda e: (e[1], e[2], e[0]))]
