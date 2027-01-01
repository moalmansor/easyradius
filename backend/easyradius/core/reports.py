"""Reports: usage by user, plan, site and day, the busiest hours, and failed sign-ins. On the page, and as files."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import i18n, papers, tables
from .models import Tenant

Key = Literal["usage_user", "usage_plan", "usage_site", "usage_day", "busiest_hours", "failed_logins"]
KEYS: tuple[Key, ...] = ("usage_user", "usage_plan", "usage_site", "usage_day", "busiest_hours", "failed_logins")
Format = Literal["csv", "xlsx", "pdf"]
Kind = Literal["text", "number", "bytes", "duration", "day", "hour", "moment", "reason"]
MOST = {"csv": 20_000, "xlsx": 20_000, "pdf": 1_000}
MEDIA = {"csv": "text/csv; charset=utf-8", "xlsx": tables.XLSX, "pdf": "application/pdf"}

_USAGE: tuple[tuple[str, Kind], ...] = (
    ("people", "number"), ("connections", "number"), ("time", "duration"),
    ("down", "bytes"), ("up", "bytes"), ("total", "bytes"),
)  # fmt: skip
COLUMNS: dict[Key, tuple[tuple[str, Kind], ...]] = {
    "usage_user": (("user", "text"), ("plan", "text"), *_USAGE[1:]),
    "usage_plan": (("plan", "text"), *_USAGE),
    "usage_site": (("site", "text"), *_USAGE),
    "usage_day": (("day", "day"), *_USAGE),
    "busiest_hours": (("hour", "hour"), ("average_people", "number"), ("total", "bytes")),
    "failed_logins": (("reason", "reason"), ("times", "number"), ("people", "number"), ("last", "moment")),
}


@dataclass(frozen=True)
class Filters:
    """Both days are included. They are days in the time zone of the organization."""

    first_day: date
    last_day: date
    site: UUID | None = None
    plan: UUID | None = None


_SUMS = """count(DISTINCT g.user_id) AS people, sum(g.sessions)::bigint AS connections, sum(g.seconds)::bigint AS time,
  sum(g.bytes_out)::bigint AS down, sum(g.bytes_in)::bigint AS up, sum(g.bytes_in + g.bytes_out)::bigint AS total"""
_FROM = """FROM radius.usage_daily g WHERE g.tenant_id = :t AND g.day BETWEEN :a AND :b
  AND (cast(:site AS uuid) IS NULL OR g.site_id = :site) AND (cast(:plan AS uuid) IS NULL OR g.plan_id = :plan)"""
_PERSON = """CASE WHEN u.kind = 'voucher' THEN upper(u.username::text)
  ELSE coalesce(nullif(u.full_name, ''), u.username::text) END"""
# Put together from fixed parts only; every value is a parameter.
_QUERIES: dict[Key, str] = {
    "usage_user": f"""SELECT coalesce({_PERSON}, '?') AS "user", p.name AS plan, s.*, u.id FROM (
        SELECT g.user_id AS who, {_SUMS} {_FROM} GROUP BY g.user_id ORDER BY total DESC LIMIT :limit) s
      LEFT JOIN users u ON u.id = s.who LEFT JOIN plans p ON p.id = u.plan_id ORDER BY s.total DESC, 1""",
    "usage_plan": f"""SELECT coalesce(p.name, '-') AS plan, s.*
      FROM (SELECT g.plan_id, {_SUMS} {_FROM} GROUP BY g.plan_id) s
      LEFT JOIN plans p ON p.id = s.plan_id ORDER BY s.total DESC, 1 LIMIT :limit""",
    "usage_site": f"""SELECT coalesce(l.name, '-') AS site, s.*
      FROM (SELECT g.site_id, {_SUMS} {_FROM} GROUP BY g.site_id) s
      LEFT JOIN sites l ON l.id = s.site_id ORDER BY s.total DESC, 1 LIMIT :limit""",
    "usage_day": f"SELECT g.day, {_SUMS} {_FROM} GROUP BY g.day ORDER BY g.day LIMIT :limit",
    # Every hour of the day, also the quiet ones. The average counts only days that have passed.
    "busiest_hours": """SELECT n AS hour,
        round(count(DISTINCT (x.subject_id, x.hour_start)) / cast(:days AS numeric), 1)::float8 AS average_people,
        coalesce(sum(x.bytes_in + x.bytes_out), 0)::bigint AS total
      FROM generate_series(0, 23) n LEFT JOIN (SELECT h.*,
          extract(hour FROM h.hour_start AT TIME ZONE :z)::integer AS local
        FROM radius.usage_hourly h WHERE h.tenant_id = :t AND h.hour_start >= cast(:a AS timestamp) AT TIME ZONE :z
          AND h.hour_start < (cast(:b AS timestamp) + interval '1 day') AT TIME ZONE :z
          AND (cast(:site AS uuid) IS NULL OR h.site_id = :site)
          AND (cast(:plan AS uuid) IS NULL OR h.plan_id = :plan)) x
      ON x.local = n GROUP BY n ORDER BY n LIMIT :limit""",
    "failed_logins": """SELECT e.reason_code AS reason, count(*) AS times,
        count(DISTINCT coalesce(e.user_id::text, e.username)) AS people,
        max(e.at) AS last FROM radius.login_events e LEFT JOIN users u ON u.id = e.user_id
      WHERE e.tenant_id = :t AND NOT e.accepted AND e.source = 'radius'
        AND e.at >= cast(:a AS timestamp) AT TIME ZONE :z
        AND e.at < (cast(:b AS timestamp) + interval '1 day') AT TIME ZONE :z
        AND (cast(:site AS uuid) IS NULL OR e.site_id = :site) AND (cast(:plan AS uuid) IS NULL OR u.plan_id = :plan)
      GROUP BY e.reason_code ORDER BY times DESC, 1 LIMIT :limit""",
}


def today(tenant: Tenant) -> date:
    return datetime.now(ZoneInfo(tenant.time_zone)).date()


def rows(db: Session, tenant: Tenant, key: Key, filters: Filters, limit: int) -> list[dict[str, Any]]:
    passed = (min(filters.last_day, today(tenant)) - filters.first_day).days + 1
    found = db.execute(
        text(_QUERIES[key]),
        {
            "t": tenant.id, "z": tenant.time_zone, "a": filters.first_day, "b": filters.last_day, "site": filters.site,
            "plan": filters.plan, "limit": limit, "days": max(passed, 1),
        },
    )  # fmt: skip
    names = [name for name, _ in COLUMNS[key]] + (["id"] if key == "usage_user" else [])
    return [{k: r[k] for k in names} for r in found.mappings()]


# ---------------------------------------------------------------- as a file
def span(filters: Filters) -> dict[str, str]:
    """The marks keep the order of a date inside an Arabic sentence."""
    return {"first": f"\u200e{filters.first_day}\u200e", "last": f"\u200e{filters.last_day}\u200e"}


def _number(value: float) -> str:
    return f"{value:,.1f}".removesuffix(".0")


def size(value: int) -> str:
    """1 GB = 1000 MB, like everywhere in EasyRADIUS."""
    for unit, much in (("TB", 10**12), ("GB", 10**9), ("MB", 10**6)):
        if value >= much:
            return f"{_number(value / much)} {unit}"
    return f"{_number(value / 1000)} kB"


def duration(language: str, seconds: int) -> str:
    return i18n.text(language, "reports", "duration", hours=seconds // 3600, minutes=f"{seconds % 3600 // 60:02d}")


def _shown(value: Any, kind: Kind, language: str, zone: ZoneInfo) -> str:
    if value is None:
        return ""
    match kind:
        case "bytes":
            return size(value)
        case "duration":
            return duration(language, value)
        case "hour":
            return f"{value:02d}:00"
        case "day":
            return str(value)
        case "moment":
            return str(value.astimezone(zone).strftime("%Y-%m-%d %H:%M"))
        case "reason":
            return reason(language, value)
        case "number":
            return _number(value)
    return str(value)


def reason(language: str, code: str) -> str:
    try:
        return i18n.text(language, "reasons", code)
    except KeyError:
        return i18n.text(language, "reasons", "unknown_error")


def _plain(value: Any, kind: Kind, language: str, zone: ZoneInfo) -> Any:
    """In a table for further work, numbers stay numbers: bytes and seconds without a unit."""
    return value if kind in ("bytes", "duration", "number") else _shown(value, kind, language, zone)


def make_file(
    db: Session, tenant: Tenant, key: Key, filters: Filters, form: Format, language: str, logo: bytes | None = None
) -> tuple[bytes, str]:
    """The file, and its name."""
    zone = ZoneInfo(tenant.time_zone)
    found = rows(db, tenant, key, filters, MOST[form])
    columns = COLUMNS[key]
    unit = {"bytes": " (bytes)", "duration": " (s)"} if form != "pdf" else {}
    head = [i18n.text(language, "reports", f"column.{n}") + unit.get(kind, "") for n, kind in columns]
    title = i18n.text(language, "reports", f"title.{key}")
    name = f"{key.replace('_', '-')}-{filters.first_day}-{filters.last_day}.{form}"
    if form == "pdf":
        period = i18n.text(language, "reports", "period", **span(filters))
        body = [[_shown(r[n], kind, language, zone) for n, kind in columns] for r in found]
        ends = [kind in ("bytes", "duration", "number") for _, kind in columns]
        empty = i18n.text(language, "reports", "empty")
        made = papers.table(tenant.name, title, period, head, body, ends, empty, logo, right_to_left=language == "ar")
        return made, name
    lines: Sequence[Sequence[object]] = [head, *([_plain(r[n], k, language, zone) for n, k in columns] for r in found)]
    if form == "csv":
        return tables.write_csv(lines), name
    return tables.write_sheet(lines, right_to_left=language == "ar"), name


# ---------------------------------------------------------------- by email, again and again
def next_run(now: datetime, zone: str, frequency: str, send_on: int | None, hour: int, minute: int) -> datetime:
    """The next moment after `now`, in local time: every day, on a weekday (1 = Monday), or on a day of the month."""
    local = now.astimezone(ZoneInfo(zone))
    for ahead in range(70):
        day = local.date() + timedelta(days=ahead)
        last = (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if frequency == "weekly" and day.isoweekday() != (send_on or 1):
            continue
        if frequency == "monthly" and day.day != min(send_on or 1, last.day):
            continue
        at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo(zone)).astimezone(UTC)
        if at > now:
            return at
    raise AssertionError("every rule has a day within 70 days")


def period_of(frequency: str, day: date) -> tuple[date, date]:
    """What a report that is sent on this day is about: yesterday, the last 7 days, or the last month."""
    yesterday = day - timedelta(days=1)
    if frequency == "daily":
        return yesterday, yesterday
    if frequency == "weekly":
        return day - timedelta(days=7), yesterday
    last = day.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


def filters_of(stored: dict[str, Any], frequency: str, day: date) -> Filters:
    first, last = period_of(frequency, day)
    clean = json.loads(json.dumps(stored))
    return Filters(first, last, *(UUID(clean[k]) if clean.get(k) else None for k in ("site", "plan")))
