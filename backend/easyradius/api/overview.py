"""Health of the server and the record of changes."""

import csv
import io
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import ColumnElement, or_, select

from ..core import health
from ..core.models import AuditEntry, HealthCheck, Node
from .deps import Caller, needs

router = APIRouter()
Viewer = Annotated[Caller, Depends(needs("dashboard.view"), scope="function")]
Auditor = Annotated[Caller, Depends(needs("audit.view"), scope="function")]
_ORDER = ("logins", "services", "database", "web_certificate", "disk", "clock", "freeradius_version")


class Check(BaseModel):
    key: str
    status: str
    detail: dict[str, Any]
    checked_at: datetime


class Health(BaseModel):
    status: str
    version: str | None
    checks: list[Check]


class Entry(BaseModel):
    id: int
    at: datetime
    actor_type: str
    actor: str
    action: str
    object_type: str
    object_label: str | None
    object_id: str | None
    changes: dict[str, Any] | None
    ip: str | None


class Entries(BaseModel):
    items: list[Entry]
    next_cursor: int | None


@router.get("/health", tags=["Overview"])
def read_health(who: Viewer) -> Health:
    node = who.db.scalar(select(Node).where(Node.role == "primary"))
    rows = list(who.db.scalars(select(HealthCheck).where(HealthCheck.node_id == node.id))) if node else []
    checks = [Check(key=r.check_key, status=r.status, detail=r.detail or {}, checked_at=r.checked_at) for r in rows]
    checks.sort(key=lambda c: _ORDER.index(c.key) if c.key in _ORDER else len(_ORDER))
    newest = max((c.checked_at for c in checks), default=None)
    late = newest is None or datetime.now(UTC) - newest > health.STALE
    states = {c.status for c in checks}
    status = "unknown" if late else "problem" if "problem" in states else "warning" if "warning" in states else "ok"
    return Health(status=status, version=node.app_version if node else None, checks=checks)


def _filters(q: str, action: str, days: int | None) -> list[ColumnElement[bool]]:
    found: list[ColumnElement[bool]] = []
    q, action = q.replace("\0", ""), action.replace("\0", "")  # PostgreSQL can't store or find this character
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        found.append(or_(AuditEntry.actor_label.ilike(like), AuditEntry.object_label.ilike(like)))
    if action:
        found.append(AuditEntry.action.startswith(action, autoescape=True))
    if days:
        found.append(AuditEntry.at >= datetime.now(UTC) - timedelta(days=days))
    return found


def _show(row: AuditEntry) -> Entry:
    return Entry(
        id=row.id,
        at=row.at,
        actor_type=row.actor_type,
        actor=row.actor_label,
        action=row.action,
        object_type=row.object_type,
        object_label=row.object_label,
        object_id=row.object_id,
        changes=row.changes,
        ip=str(row.ip) if row.ip else None,
    )


def _safe(value: object) -> str:
    """A cell that starts like a formula could run in a spreadsheet, so it gets a leading apostrophe."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.lstrip()[:1] in {"=", "+", "-", "@", "\t"} else text


@router.get("/audit-log", tags=["Audit log"], response_model=Entries)
def audit_log(
    who: Auditor,
    q: Annotated[str, Query(max_length=100)] = "",
    action: Annotated[str, Query(max_length=40)] = "",
    days: Annotated[int | None, Query(ge=1, le=3650)] = None,
    cursor: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    format: Literal["json", "csv"] = "json",
) -> Entries | StreamingResponse:
    query = select(AuditEntry).where(*_filters(q, action, days)).order_by(AuditEntry.id.desc())
    if format == "csv":
        rows = [_show(row) for row in who.db.scalars(query.limit(50_000))]

        def lines() -> Iterator[str]:
            yield "\ufeff"  # so that spreadsheets read Arabic correctly
            for number in range(0, len(rows) + 1, 500):
                part = io.StringIO()
                writer = csv.writer(part)
                if number == 0:
                    writer.writerow(["time (UTC)", "who", "action", "type", "name", "changes", "address"])
                for r in rows[number : number + 500]:
                    values = (
                        r.at.isoformat(),
                        r.actor,
                        r.action,
                        r.object_type,
                        r.object_label,
                        r.changes,
                        r.ip,
                    )
                    writer.writerow([_safe(v) for v in values])
                yield part.getvalue()

        headers = {"Content-Disposition": 'attachment; filename="audit-log.csv"'}
        return StreamingResponse(lines(), media_type="text/csv; charset=utf-8", headers=headers)
    if cursor:
        query = query.where(AuditEntry.id < cursor)
    found = [_show(row) for row in who.db.scalars(query.limit(limit + 1))]
    more = len(found) > limit
    return Entries(items=found[:limit], next_cursor=found[limit - 1].id if more else None)
