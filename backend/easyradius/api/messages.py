"""Messages to users: when they are sent, their texts in both languages, and the provider for SMS."""

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, select, text

from ..core import crypto, i18n, ratelimit, settings
from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.models import MessageProvider, MessageTemplate
from ..messaging import email, notices, sms
from .deps import Caller, needs
from .schemas import Done, Language, Shape

router = APIRouter(tags=["Messages"])
Manager = Annotated[Caller, Depends(needs("messages.manage"), scope="function")]
Owner = Annotated[Caller, Depends(needs("settings.manage"), scope="function")]


class Switches(notices.UserMessages):
    """What is sent to users. `language` is the language of these messages."""

    language: Language = "en"


class SwitchesInfo(Switches):
    email_ready: bool
    sms_ready: bool


class Words(Shape):
    event: notices.Event
    channel: notices.Channel
    language: Language
    subject: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=150, pattern=r"^[^\x00-\x1f\x7f]*$")] | None
    ) = None
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$")]


class WordsInfo(Words):
    """`own`: somebody changed this text. `words`: what can stand in { }."""

    own: bool
    words: list[str]


class Preview(BaseModel):
    subject: str | None
    body: str
    parts: int


class SmsInfo(BaseModel):
    """The secret is never sent back."""

    configured: bool
    settings: sms.SmsSettings | None = None
    secret_set: bool = False
    last_test_at: datetime | None = None
    last_test_ok: bool | None = None


class SmsChange(sms.SmsSettings):
    """Leave out `secret` to keep the stored one."""

    secret: Annotated[str | None, Field(max_length=500, pattern=r"^[^\x00-\x1f\x7f]*$")] = None


class SmsTest(Shape):
    to: Annotated[str, Field(min_length=5, max_length=30)]


class Sent(BaseModel):
    at: datetime
    event: str
    channel: str
    recipient: str
    user_id: UUID | None
    status: str
    error: str | None


# ---------------------------------------------------------------- when
@router.get("/settings/messages")
def read(who: Manager) -> SwitchesInfo:
    return SwitchesInfo(
        **notices.chosen(who.db, who.tenant.id).model_dump(),
        language=who.tenant.message_language,  # type: ignore[arg-type]
        email_ready=email.provider(who.db, who.tenant.id) is not None,
        sms_ready=sms.provider(who.db, who.tenant.id) is not None,
    )


@router.put("/settings/messages")
def change(data: Switches, who: Manager) -> SwitchesInfo:
    before = read(who)
    if (data.usage_email or data.expiring_email) and not before.email_ready:
        raise AppError("email_not_set_up")
    if (data.usage_sms or data.expiring_sms) and not before.sms_ready:
        raise AppError("sms_not_set_up")
    new = notices.UserMessages(**data.model_dump(exclude={"language"}))
    settings.save(who.db, "user_messages", new, who.tenant.id, who.admin.id)
    who.tenant.message_language = data.language
    who.db.flush()
    changes = difference(before.model_dump(include=set(Switches.model_fields)), data.model_dump())
    if changes:
        record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "messages", None, changes)
    return read(who)


# ---------------------------------------------------------------- texts
def _words(who: Caller, event: notices.Event, channel: notices.Channel, language: Language) -> WordsInfo:
    subject, body = notices.template(who.db, who.tenant.id, event, channel, language)
    own = (subject, body) != notices.default(event, channel, language)
    return WordsInfo(event=event, channel=channel, language=language, subject=subject, body=body, own=own,
                     words=list(notices.PLACEHOLDERS[event]))  # fmt: skip


@router.get("/message-templates")
def read_templates(who: Manager) -> list[WordsInfo]:
    channels: tuple[notices.Channel, ...] = ("email", "sms")
    languages: tuple[Language, ...] = ("en", "ar")
    return [_words(who, e, c, lang) for e in notices.EVENTS for c in channels for lang in languages]


def _clear(who: Caller, data: Words) -> None:
    who.db.execute(
        delete(MessageTemplate).where(
            MessageTemplate.tenant_id == who.tenant.id, MessageTemplate.event == data.event,
            MessageTemplate.channel == data.channel, MessageTemplate.language == data.language,
        )
    )  # fmt: skip


@router.put("/message-templates")
def change_template(data: Words, who: Manager) -> WordsInfo:
    """The same text as ours removes the own text."""
    notices.check(data.event, data.subject, data.body)
    if data.channel == "email" and not data.subject:
        raise AppError("subject_missing", field="subject")
    subject = data.subject if data.channel == "email" else None
    _clear(who, data)
    if (subject, data.body) != notices.default(data.event, data.channel, data.language):
        who.db.add(MessageTemplate(tenant_id=who.tenant.id, **data.model_dump(exclude={"subject"}), subject=subject))
    who.db.flush()
    label = f"{data.event} · {data.channel} · {data.language}"
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "message_text", label)
    return _words(who, data.event, data.channel, data.language)


@router.post("/message-templates/reset")
def reset_template(data: Words, who: Manager) -> WordsInfo:
    """Back to our text."""
    _clear(who, data)
    who.db.flush()
    label = f"{data.event} · {data.channel} · {data.language}"
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "message_text", label)
    return _words(who, data.event, data.channel, data.language)


@router.post("/message-templates/preview")
def preview(data: Words, who: Manager) -> Preview:
    """The text as a person receives it, with an example. `parts`: how many SMS it costs."""
    notices.check(data.event, data.subject, data.body)
    values = notices.example(who.tenant, data.event, data.language)
    body = notices.fill(data.body, values)
    short, long = (160, 153) if body.isascii() else (70, 67)
    parts = 1 if len(body) <= short else -(-len(body) // long)
    return Preview(subject=notices.fill(data.subject or "", values) or None, body=body, parts=parts)


@router.get("/messages")
def sent(who: Manager) -> list[Sent]:
    """The last 100 messages, without their text."""
    rows = who.db.execute(
        text(
            "SELECT created_at AS at, event, channel, recipient, user_id, status, error FROM messages"
            " WHERE tenant_id = :t ORDER BY created_at DESC LIMIT 100"
        ),
        {"t": who.tenant.id},
    )
    return [Sent(**r) for r in rows.mappings()]


# ---------------------------------------------------------------- SMS
@router.get("/settings/providers/sms")
def read_sms(who: Owner) -> SmsInfo:
    found = sms.provider(who.db, who.tenant.id)
    if found is None:
        return SmsInfo(configured=False)
    row, chosen, secret = found
    return SmsInfo(configured=True, settings=chosen, secret_set=bool(secret), last_test_at=row.last_test_at,
                   last_test_ok=row.last_test_ok)  # fmt: skip


@router.put("/settings/providers/sms")
def change_sms(data: SmsChange, who: Owner) -> SmsInfo:
    before = read_sms(who)
    new: dict[str, Any] = data.model_dump(exclude={"secret"})
    old: dict[str, Any] = before.settings.model_dump() if before.settings else {}
    moved = any(new[k] != old.get(k) for k in ("provider", "account", "url"))
    if before.secret_set and moved and data.secret is None:
        # A stored secret must not be sent to another server.
        raise AppError("sms_secret_again", field="secret")
    if data.provider != "other" and not data.secret and not before.secret_set:
        raise AppError("sms_secret_missing", field="secret")
    row = who.db.scalar(select(MessageProvider).where(MessageProvider.channel == "sms"))
    if row is None:
        row = MessageProvider(tenant_id=who.tenant.id, channel="sms", provider_key=data.provider, config=new)
        who.db.add(row)
        who.db.flush()
    row.provider_key, row.config = data.provider, new
    row.last_test_at = row.last_test_ok = None
    if data.secret is not None:
        row.credentials_enc = crypto.encrypt(data.secret.encode(), email.bound(row.id)) if data.secret else None
    changes = difference(old, new)
    if data.secret is not None:
        changes["secret"] = {"from": None, "to": "•••"}
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "sms", None, changes)
    who.db.flush()
    return read_sms(who)


@router.delete("/settings/providers/sms")
def remove_sms(who: Owner) -> Done:
    """SMS to users stop, too."""
    who.db.execute(delete(MessageProvider).where(MessageProvider.channel == "sms"))
    on = notices.chosen(who.db, who.tenant.id).model_copy(update={"usage_sms": False, "expiring_sms": False})
    settings.save(who.db, "user_messages", on, who.tenant.id, who.admin.id)
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "sms")
    return Done()


@router.post("/settings/providers/sms/test")
def test_sms(data: SmsTest, who: Owner) -> Done:
    """Sends at once and waits, so the answer is the real one."""
    limit = str(who.admin.id)
    if ratelimit.tests_by_admin.blocked(limit):
        raise AppError("too_many_attempts")
    ratelimit.tests_by_admin.add(limit)
    found = sms.provider(who.db, who.tenant.id)
    if found is None:
        raise AppError("sms_not_set_up")
    row, chosen, secret = found
    to = sms.number(data.to, chosen.country_code)
    if to is None:
        raise AppError("phone_wrong", field="to")
    row.last_test_at, row.last_test_ok = datetime.now(UTC), False
    try:
        sms.send(chosen, secret, to, i18n.text(who.language, "messages", "test"))
    except AppError:
        who.db.commit()
        raise
    row.last_test_ok = True
    return Done()
