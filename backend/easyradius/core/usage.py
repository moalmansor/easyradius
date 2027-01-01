"""How much of an allowance is used, and giving more. The counting itself is done in the database."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal, NamedTuple
from uuid import UUID

from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from . import access, people
from .errors import AppError
from .models import AllowanceAdjustment, BulkOperation


class Part(NamedTuple):
    """Data in bytes, or time in seconds. `limit` is None without a limit, `ends` is None when it never starts again."""

    limit: int | None
    used: int
    period: str
    starts: datetime | None
    ends: datetime | None
    extra: int


class Allowance(NamedTuple):
    data: Part
    time: Part
    on_limit: Literal["block", "slow"]
    state: Literal["ok", "data", "time"]


def allowance(db: Session, user: UUID, phone: UUID | None = None) -> Allowance:
    row = db.execute(
        text(
            """SELECT a.*, nullif(a.data_starts, '-infinity') AS data_from,
                 nullif(a.time_starts, '-infinity') AS time_from
               FROM (SELECT (radius.allowance(:u, :p)).*) a"""
        ),
        {"u": user, "p": phone},
    )
    a = row.mappings().one()
    data = Part(a["data_limit"], a["data_used"], a["data_period"], a["data_from"], a["data_ends"],
                (a["data_limit"] or 0) - (a["plan_data"] or 0))  # fmt: skip
    time = Part(a["time_limit"], a["time_used"], a["time_period"], a["time_from"], a["time_ends"],
                (a["time_limit"] or 0) - (a["plan_time"] or 0))  # fmt: skip
    return Allowance(data, time, a["on_limit"], a["state"])


def _adjust(
    db: Session, tenant: UUID, admin: UUID, user: UUID, kind: str, rows: Sequence[AllowanceAdjustment]
) -> BulkOperation:
    """Written down so that it can be taken back, and used at once for connections that are open."""
    db.add_all(rows)
    db.flush()
    row = people.keep(db, tenant, admin, kind, {})
    row.total = row.succeeded = 1
    row.undo_data = {"before": {}, "created": [], "adjustments": [str(r.id) for r in rows], "people": [str(user)]}
    db.flush()
    access.check_connections(db, [user])
    return row


_STARTS = {
    "data": text("(SELECT data_starts FROM radius.allowance(cast(:start_user AS uuid), NULL))"),
    "time": text("(SELECT time_starts FROM radius.allowance(cast(:start_user AS uuid), NULL))"),
}


def _start(user: UUID, kind: Literal["data", "time"]) -> Any:
    return _STARTS[kind].bindparams(start_user=user)


def add(db: Session, tenant: UUID, admin: UUID, user: UUID, *, data: int = 0, seconds: int = 0) -> BulkOperation:
    now = allowance(db, user)
    if (data and now.data.limit is None) or (seconds and now.time.limit is None):
        raise AppError("no_allowance")
    rows = []
    if data:
        rows.append(_row(user, admin, "extra_data", data, _start(user, "data")))
    if seconds:
        rows.append(_row(user, admin, "extra_time", seconds, _start(user, "time")))
    return _adjust(db, tenant, admin, user, "add_allowance", rows)


def reset(db: Session, tenant: UUID, admin: UUID, user: UUID) -> BulkOperation:
    """Starts this period again with nothing used. The real usage stays in the reports."""
    now = allowance(db, user)
    rows = []
    if now.data.limit is not None and now.data.used:
        rows.append(_row(user, admin, "reset_data", now.data.used, _start(user, "data")))
    if now.time.limit is not None and now.time.used:
        rows.append(_row(user, admin, "reset_time", now.time.used, _start(user, "time")))
    if not rows:
        raise AppError("nothing_used")
    return _adjust(db, tenant, admin, user, "reset_usage", rows)


def _row(user: UUID, admin: UUID, kind: str, amount: int, starts: Any) -> AllowanceAdjustment:
    return AllowanceAdjustment(user_id=user, kind=kind, amount=amount, period_start=starts, created_by=admin)


def take_back(db: Session, ids: list[str], users: list[str]) -> None:
    db.execute(delete(AllowanceAdjustment).where(AllowanceAdjustment.id.in_([UUID(i) for i in ids])))
    access.check_connections(db, [UUID(u) for u in users])
