"""The record of who changed what. Rows can be added, never changed or removed by the application."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from .models import Address, AuditEntry

_SECRET_WORDS = ("password", "secret", "token", "code", "key", "certificate")
MASK = "•••"


@dataclass(frozen=True)
class Actor:
    kind: str  # admin, system or cli
    label: str
    id: UUID | None = None
    ip: Address | None = None


CLI = Actor("cli", "easyradius command")
SYSTEM = Actor("system", "EasyRADIUS")


def _mask(name: str, value: Any) -> Any:
    return MASK if value and any(word in name for word in _SECRET_WORDS) else value


def difference(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    return {
        name: {"from": _mask(name, before.get(name)), "to": _mask(name, value)}
        for name, value in after.items()
        if before.get(name) != value
    }


def record(
    db: Session,
    actor: Actor,
    tenant: UUID | None,
    action: str,
    object_type: str,
    object_id: object = None,
    object_label: str | None = None,
    changes: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEntry(
            tenant_id=tenant,
            actor_type=actor.kind,
            actor_id=actor.id,
            actor_label=actor.label,
            action=action,
            object_type=object_type,
            object_id=str(object_id) if object_id is not None else None,
            object_label=object_label,
            changes=changes,
            ip=actor.ip,
        )
    )
