"""Changes to users that are done to one or to many, always with a way back."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import access
from .errors import AppError
from .models import BulkOperation, Plan, User

UNDO = timedelta(hours=24)
Action = Literal["pause", "disable", "enable", "delete", "restore", "move", "extend", "set_end"]
_DATES = ("paused_until", "expires_at", "deleted_at")
_KEPT = ("plan_id", "status", *_DATES)


def snapshot(user: User) -> dict[str, Any]:
    return {k: (str(v) if isinstance(v, UUID) else v.isoformat() if isinstance(v, datetime) else v)
            for k in _KEPT for v in [getattr(user, k)]}  # fmt: skip


def _put_back(user: User, old: dict[str, Any]) -> None:
    def real(name: str, value: Any) -> Any:
        if value is None:
            return None
        return UUID(value) if name == "plan_id" else datetime.fromisoformat(value) if name in _DATES else value

    for name, value in old.items():
        setattr(user, name, real(name, value))
    user.updated_at = datetime.now(UTC)


def change(
    user: User, action: Action, now: datetime, *, plan: Plan | None = None, until: datetime | None = None, days: int = 0
) -> None:
    user.updated_at = now
    match action:
        case "pause":
            user.status, user.paused_until = "paused", until
        case "disable":
            user.status, user.paused_until = "disabled", None
        case "enable":
            user.status, user.paused_until = "active", None
        case "delete":
            user.deleted_at = now
        case "restore":
            user.deleted_at = None
        case "move":
            access.give_plan(user, plan, now)
        case "extend":
            if user.expires_at:
                user.expires_at = max(user.expires_at, now) + timedelta(days=days)
        case "set_end":
            user.expires_at = until


def keep(
    db: Session,
    tenant: UUID,
    admin: UUID | None,
    kind: str,
    before: dict[str, dict[str, Any]],
    created: Sequence[UUID] = (),
    into: BulkOperation | None = None,
) -> BulkOperation:
    """What is needed to take it back. Without secrets: only status, plan and dates."""
    now = datetime.now(UTC)
    row = into or BulkOperation(tenant_id=tenant, kind=kind, created_by=admin)
    row.status, row.finished_at, row.undo_until = "done", now, now + UNDO
    row.total = row.succeeded = len(before) + len(created)
    row.undo_data = {"before": before, "created": [str(c) for c in created]}
    db.add(row)
    db.flush()
    return row


def undo(db: Session, operation: UUID) -> BulkOperation:
    row = db.get(BulkOperation, operation, with_for_update=True)
    if row is None or row.status != "done" or not row.undo_data or not row.undo_until:
        raise AppError("nothing_to_undo")
    if row.undo_until < datetime.now(UTC):
        raise AppError("nothing_to_undo")
    before: dict[str, dict[str, Any]] = row.undo_data["before"]
    ids = [UUID(i) for i in before]
    for user in db.scalars(select(User).where(User.id.in_(ids))):
        old = before[str(user.id)]
        if old.get("plan_id") and not db.get(Plan, UUID(old["plan_id"])):
            old = {**old, "plan_id": None}
        _put_back(user, old)
    flush_or_taken(db)
    made = [UUID(i) for i in row.undo_data["created"]]
    for user in db.scalars(select(User).where(User.id.in_(made))):
        user.deleted_at = datetime.now(UTC)
    if row.undo_data.get("adjustments"):
        from . import usage

        usage.take_back(db, row.undo_data["adjustments"], row.undo_data["people"])
    row.status, row.undo_data = "undone", None
    flush_or_taken(db)
    access.write_user_answers(db, ids)
    access.check_connections(db, ids + made)
    return row


def flush_or_taken(db: Session) -> None:
    """Names and numbers are unique; the database has the last word."""
    from sqlalchemy.exc import IntegrityError

    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as error:
        number = "users_reference_idx" in str(error.orig)
        raise AppError(
            "number_in_use" if number else "username_in_use", field="reference_number" if number else "username"
        ) from error
