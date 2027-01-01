"""Messages to users: 80% and 100% of the allowance, and before the account ends."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core import i18n, reports, settings, usage
from ..core.errors import AppError
from ..core.models import MessageTemplate, Tenant, User

Event = Literal["usage_80", "usage_100", "expiring"]
Channel = Literal["email", "sms"]
EVENTS: tuple[Event, ...] = ("usage_80", "usage_100", "expiring")
USAGE = ("name", "organization", "plan", "used", "limit", "left", "percent", "starts_again")
PLACEHOLDERS: dict[Event, tuple[str, ...]] = {
    "usage_80": USAGE,
    "usage_100": USAGE,
    "expiring": ("name", "organization", "plan", "end", "days"),
}
_MARK = re.compile(r"\{([^{}]*)\}")


class UserMessages(BaseModel):
    """Key `user_messages`, one per organization. Nothing is sent until somebody turns it on."""

    usage_email: bool = False
    usage_sms: bool = False
    expiring_email: bool = False
    expiring_sms: bool = False
    expiring_days: Annotated[int, Field(ge=1, le=60)] = 3


def chosen(db: Session, tenant: UUID) -> UserMessages:
    return settings.load(db, "user_messages", UserMessages, tenant) or UserMessages()


def check(event: Event, *parts: str | None) -> None:
    """Names a word in { } that means nothing, before somebody receives it."""
    for part in parts:
        for name in _MARK.findall(part or ""):
            if name not in PLACEHOLDERS[event]:
                raise AppError("placeholder_unknown", field="body", name=name or " ")


def fill(template: str, values: dict[str, str]) -> str:
    """Only our own words are replaced. Nothing in the text or in a name can do more."""
    return _MARK.sub(lambda m: values.get(m[1], m[0]), template)


def default(event: Event, channel: Channel, language: str) -> tuple[str | None, str]:
    body = i18n.text(language, "messages", f"{event}.{channel}")
    return (i18n.text(language, "messages", f"{event}.subject") if channel == "email" else None), body


def template(db: Session, tenant: UUID, event: Event, channel: Channel, language: str) -> tuple[str | None, str]:
    row = db.scalar(
        select(MessageTemplate).where(
            MessageTemplate.tenant_id == tenant, MessageTemplate.event == event,
            MessageTemplate.channel == channel, MessageTemplate.language == language,
        )
    )  # fmt: skip
    return (row.subject, row.body) if row else default(event, channel, language)


def _moment(at: datetime | None, tenant: Tenant, language: str) -> str:
    if at is None:
        return i18n.text(language, "messages", "never")
    return at.astimezone(ZoneInfo(tenant.time_zone)).strftime("\u200e%Y-%m-%d %H:%M\u200e")


def usage_values(
    tenant: Tenant, language: str, name: str, plan: str, part: usage.Part, *, data: bool
) -> dict[str, str]:
    def much(value: int) -> str:
        value = max(value, 0)
        # Numbers with a unit keep their order inside an Arabic sentence.
        return f"\u200e{reports.size(value)}\u200e" if data else reports.duration(language, value)

    limit = part.limit or 1
    return {
        "name": name, "organization": tenant.name, "plan": plan, "used": much(part.used), "limit": much(limit),
        "left": much(limit - part.used), "percent": f"{min(part.used * 100 // limit, 100)}%",
        "starts_again": _moment(part.ends, tenant, language),
    }  # fmt: skip


def ending_values(tenant: Tenant, language: str, name: str, plan: str, end: datetime, now: datetime) -> dict[str, str]:
    zone = ZoneInfo(tenant.time_zone)
    days = max((end.astimezone(zone).date() - now.astimezone(zone).date()).days, 0)
    return {
        "name": name,
        "organization": tenant.name,
        "plan": plan,
        "end": _moment(end, tenant, language),
        "days": str(days),
    }


def example(tenant: Tenant, event: Event, language: str) -> dict[str, str]:
    """For the preview, before anybody reached a limit."""
    now = datetime.now(UTC)
    name, plan = i18n.text(language, "messages", "example.name"), i18n.text(language, "messages", "example.plan")
    if event == "expiring":
        return ending_values(tenant, language, name, plan, now + timedelta(days=3), now)
    used = 8_000_000_000 if event == "usage_80" else 10_000_000_000
    part = usage.Part(10_000_000_000, used, "month", now, now + timedelta(days=9), 0)
    return usage_values(tenant, language, name, plan, part, data=True)


def _queue(
    db: Session, tenant: Tenant, user: User, event: Event, when: str, on: dict[Channel, bool], values: Any
) -> int:
    """One message for each event, person, period and way. The database refuses a second one."""
    from ..jobs import app as jobs

    made = 0
    for channel, to in (("email", user.email), ("sms", user.phone)):
        if not on[channel] or not to:  # type: ignore[index]
            continue
        row = db.scalar(
            text(
                """INSERT INTO messages (tenant_id, user_id, event, channel, recipient, dedupe_key)
                   VALUES (:t, :u, :e, :c, :r, :k) ON CONFLICT DO NOTHING RETURNING id"""
            ),
            {
                "t": tenant.id,
                "u": user.id,
                "e": event,
                "c": channel,
                "r": to,
                "k": f"{event}:{channel}:{user.id}:{when}",
            },
        )
        if row:
            jobs.queue_notice(db, row, tenant.message_language, values)
            made += 1
    return made


def look(db: Session) -> int:
    """Every 5 minutes: who passed a limit, and whose account ends soon?"""
    made = 0
    for tenant in db.scalars(select(Tenant)):
        on = chosen(db, tenant.id)
        if on.usage_email or on.usage_sms:
            made += _usage(db, tenant, {"email": on.usage_email, "sms": on.usage_sms})
        if on.expiring_email or on.expiring_sms:
            made += _ending(db, tenant, {"email": on.expiring_email, "sms": on.expiring_sms}, on.expiring_days)
    return made


def _name(user: User) -> str:
    return user.full_name or user.username


def _plans(db: Session, tenant: Tenant) -> dict[UUID, str]:
    return {r.id: r.name for r in db.execute(text("SELECT id, name FROM plans WHERE tenant_id = :t"), {"t": tenant.id})}


def _usage(db: Session, tenant: Tenant, on: dict[Channel, bool]) -> int:
    made, plans, language = 0, _plans(db, tenant), tenant.message_language
    people = db.scalars(
        select(User).where(
            User.tenant_id == tenant.id, User.kind == "person", User.deleted_at.is_(None),
            (User.email.is_not(None)) | (User.phone.is_not(None)),
            text(
                "users.id IN (SELECT subject_id FROM radius.usage_totals"
                " WHERE updated_at > now() - interval '15 minutes')"
            ),
        )
    )  # fmt: skip
    for user in people:
        now = usage.allowance(db, user.id)
        for kind, part in (("data", now.data), ("time", now.time)):
            if not part.limit or part.used * 100 < part.limit * 80:
                continue
            event: Event = "usage_100" if part.used >= part.limit else "usage_80"
            values = usage_values(
                tenant, language, _name(user), plans.get(user.plan_id or user.id, "-"), part, data=kind == "data"
            )
            # More was given by an admin: then the messages count again.
            when = f"{kind}:{part.starts.isoformat() if part.starts else f'total:{user.plan_id}'}:{part.limit}"
            made += _queue(db, tenant, user, event, when, on, values)
    return made


def _ending(db: Session, tenant: Tenant, on: dict[Channel, bool], days: int) -> int:
    made, now, plans = 0, datetime.now(UTC), _plans(db, tenant)
    people = db.scalars(
        select(User).where(
            User.tenant_id == tenant.id, User.kind == "person", User.deleted_at.is_(None), User.status != "disabled",
            User.expires_at > now, User.expires_at <= now + timedelta(days=days),
            text(
                "NOT EXISTS (SELECT 1 FROM messages m WHERE m.user_id = users.id AND m.event = 'expiring'"
                " AND m.created_at > users.expires_at - make_interval(days => :days + 1))"
            ).bindparams(days=days),
        )
    )  # fmt: skip
    for user in people:
        assert user.expires_at is not None  # asked for above
        values = ending_values(
            tenant, tenant.message_language, _name(user), plans.get(user.plan_id or user.id, "-"), user.expires_at, now
        )
        made += _queue(db, tenant, user, "expiring", user.expires_at.isoformat(), on, values)
    return made
