"""Vouchers: codes on paper that connect guests without an account of their own."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import ColumnElement, and_, func, insert, or_, select, update

from ..core import access, cards, crypto, i18n, settings
from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.files import logo
from ..core.models import ClientDevice, Plan, User, Voucher, VoucherBatch
from .deps import Caller, needs
from .schemas import Language, Moment, Name, Search, Seconds, Shape, like

router = APIRouter(tags=["Vouchers"])
Viewer = Annotated[Caller, Depends(needs("users.view"), scope="function")]
Maker = Annotated[Caller, Depends(needs("vouchers.create"), scope="function")]
State = Literal["unused", "in_use", "expired", "cancelled"]
PRINT_LIMIT = 1000


class BatchNew(Shape):
    """Without `valid_for_seconds`, the plan decides how long a code works."""

    name: Name | None = None
    plan_id: UUID
    quantity: Annotated[int, Field(ge=1, le=PRINT_LIMIT)]
    people_per_code: Annotated[int, Field(ge=1, le=10_000)] = 1
    valid_for_seconds: Seconds | None = None
    valid_from: Literal["first_login", "creation"] = "first_login"
    use_before: Moment | None = None


class Batch(BaseModel):
    id: UUID
    name: str
    plan: str
    quantity: int
    people_per_code: int
    valid_for_seconds: int | None
    valid_from: str
    use_before: datetime | None
    created_at: datetime
    unused: int
    in_use: int
    expired: int
    cancelled: int


class VoucherInfo(BaseModel):
    """`devices`: how many phones and laptops used this code."""

    id: UUID
    code: str
    batch_id: UUID
    batch: str
    plan: str
    status: State
    people_per_code: int
    devices: int
    first_login_at: datetime | None
    expires_at: datetime | None


class VoucherList(BaseModel):
    items: list[VoucherInfo]
    total: int


class Cancel(Shape):
    ids: Annotated[list[UUID], Field(min_length=1, max_length=PRINT_LIMIT)]
    cancelled: bool = True


class Count(BaseModel):
    changed: int


class CardSettings(Shape):
    """`login_page`: the address of the login page of your router. With it, the QR code opens this page and fills
    in the code. Without it, the QR code holds only the code."""

    login_page: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    wifi_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None

    @field_validator("login_page")
    @classmethod
    def _web(cls, value: str | None) -> str | None:
        if value and not re.match(r"^https?://[^\s\"'<>\\]+$", value):
            raise ValueError("web_address")
        return value or None


def _status() -> dict[State, ColumnElement[bool]]:
    now = func.now()
    cancelled = Voucher.cancelled_at.is_not(None)
    late = and_(VoucherBatch.use_before < now, User.first_login_at.is_(None))
    ended = or_(User.expires_at <= now, and_(late, VoucherBatch.use_before.is_not(None)))
    expired = and_(~cancelled, func.coalesce(ended, False))
    used = and_(~cancelled, ~func.coalesce(ended, False))
    return {
        "cancelled": cancelled,
        "expired": expired,
        "in_use": and_(used, User.first_login_at.is_not(None)),
        "unused": and_(used, User.first_login_at.is_(None)),
    }


def _joined(*columns: Any) -> Any:
    return (
        select(*columns)
        .select_from(Voucher)
        .join(User, User.id == Voucher.user_id)
        .join(VoucherBatch, VoucherBatch.id == Voucher.batch_id)
        .where(User.deleted_at.is_(None))
    )


def _batches(who: Caller, only: UUID | None = None) -> list[Batch]:
    counts = [func.count().filter(c).label(k) for k, c in _status().items()]
    numbers = _joined(Voucher.batch_id.label("batch"), *counts).group_by(Voucher.batch_id)
    if only:
        numbers = numbers.where(Voucher.batch_id == only)
    found = numbers.subquery()
    query = (
        select(VoucherBatch, Plan.name, found)
        .join(Plan, Plan.id == VoucherBatch.plan_id)
        .join(found, found.c.batch == VoucherBatch.id)
        .order_by(VoucherBatch.created_at.desc())
        .limit(200)
    )
    keys = ("id", "name", "quantity", "people_per_code", "valid_for_seconds", "valid_from", "use_before", "created_at")
    return [
        Batch(**{k: getattr(b, k) for k in keys}, plan=plan, **dict(zip(_status(), rest[1:], strict=True)))
        for b, plan, *rest in who.db.execute(query)
    ]


@router.get("/voucher-batches")
def read_batches(who: Viewer) -> list[Batch]:
    return _batches(who)


@router.post("/voucher-batches", status_code=201)
def create(data: BatchNew, who: Maker) -> Batch:
    plan = who.db.get(Plan, data.plan_id)
    if plan is None or plan.archived_at:
        raise AppError("not_found", field="plan_id")
    now = datetime.now(UTC)
    if data.use_before and data.use_before <= now:
        raise AppError("in_the_past", field="use_before")
    lasts = data.valid_for_seconds or plan.valid_for_seconds
    start = data.valid_from if data.valid_for_seconds else plan.valid_from
    local = now.astimezone(ZoneInfo(who.tenant.time_zone))
    batch = VoucherBatch(
        tenant_id=who.tenant.id,
        plan_id=plan.id,
        name=data.name or f"{plan.name} {local:%Y-%m-%d %H:%M}",
        quantity=data.quantity,
        valid_for_seconds=lasts,
        valid_from=start,
        use_before=data.use_before,
        people_per_code=data.people_per_code,
        created_by=who.admin.id,
    )
    who.db.add(batch)
    who.db.flush()
    end = now + timedelta(seconds=lasts) if lasts and start == "creation" else None
    codes = _new_codes(who, data.quantity)
    ids = [UUID(bytes=crypto.random_id()) for _ in codes]
    who.db.execute(
        insert(User),
        [
            {
                "id": i,
                "tenant_id": who.tenant.id,
                "kind": "voucher",
                "username": c,
                "plan_id": plan.id,
                "expires_at": end,
            }
            for i, c in zip(ids, codes, strict=True)
        ],
    )
    who.db.execute(insert(Voucher), [{"user_id": i, "batch_id": batch.id, "serial": n} for n, i in enumerate(ids, 1)])
    changes = difference({}, {"quantity": data.quantity, "plan": plan.name, "people": data.people_per_code})
    record(who.db, who.actor, who.tenant.id, "voucher.created", "voucher_batch", batch.id, batch.name, changes)
    return _batches(who, batch.id)[0]


def _new_codes(who: Caller, count: int) -> list[str]:
    """More than 800 billion possible codes, so guessing one is hopeless while sign-ins are limited."""
    codes: set[str] = set()
    while len(codes) < count:
        more = {crypto.readable_code(1, 8) for _ in range(count - len(codes))}
        codes |= more - set(who.db.scalars(select(User.username).where(User.username.in_(more))))
    return list(codes)


@router.get("/vouchers")
def read(
    who: Viewer,
    q: Search = "",
    status: State | None = None,
    batch: UUID | None = None,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> VoucherList:
    states = _status()
    where: list[Any] = [states[status]] if status else []
    if q.strip():
        where.append(User.username.ilike(like(q.replace("-", ""))))
    if batch:
        where.append(Voucher.batch_id == batch)
    devices = select(func.count()).where(ClientDevice.user_id == User.id).correlate(User).scalar_subquery()
    query = (
        _joined(Voucher, User, VoucherBatch, Plan.name, devices, *states.values())
        .join(Plan, Plan.id == User.plan_id)
        .where(*where)
        .order_by(VoucherBatch.created_at.desc(), Voucher.serial)
        .offset(offset)
        .limit(limit)
    )
    items = [
        VoucherInfo(
            id=u.id,
            code=cards.shown(u.username),
            batch_id=b.id,
            batch=b.name,
            plan=plan,
            status=next(k for k, yes in zip(states, flags, strict=True) if yes),
            people_per_code=b.people_per_code,
            devices=used,
            first_login_at=u.first_login_at,
            expires_at=u.expires_at,
        )
        for _, u, b, plan, used, *flags in who.db.execute(query)
    ]
    return VoucherList(items=items, total=who.db.scalar(_joined(func.count()).where(*where)) or 0)


@router.post("/vouchers/cancel")
def cancel(data: Cancel, who: Maker) -> Count:
    """A cancelled code stops working at once. With `cancelled: false` it works again."""
    mine = select(User.id).where(User.id.in_(data.ids), User.kind == "voucher")
    found = who.db.scalars(
        update(Voucher)
        .where(Voucher.user_id.in_(mine))
        .values(cancelled_at=datetime.now(UTC) if data.cancelled else None)
        .returning(Voucher.user_id)
    ).all()
    access.check_connections(who.db, list(found))
    action = "voucher.cancelled" if data.cancelled else "voucher.restored"
    changes = {"codes": {"from": None, "to": len(found)}}
    record(who.db, who.actor, who.tenant.id, action, "voucher", None, None, changes)
    return Count(changed=len(found))


# ---------------------------------------------------------------- paper
def _lasts(seconds: int | None, language: str) -> str | None:
    if not seconds:
        return None
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds % size == 0 or unit == "minute":
            return i18n.count(language, f"cards.{unit}", seconds // size)
    return None


def _facts(plan: Plan, batch: VoucherBatch, language: str) -> str:
    def speed(kbps: int) -> str:
        mega = kbps / 1000
        return f"\u200e{mega:g} Mbps" if kbps >= 1000 else f"\u200e{kbps} kbps"

    parts = [_lasts(batch.valid_for_seconds, language), speed(plan.down_kbps) if plan.down_kbps else None]
    return " · ".join(p for p in parts if p)


def _target(code: str, page: str | None) -> str:
    if not page:
        return cards.shown(code)
    return f"{page}{'&' if '?' in page else '?'}username={quote(code)}&password={quote(code)}"


@router.get("/voucher-batches/{batch_id}/print", response_class=Response)
def print_cards(
    batch_id: UUID,
    who: Maker,
    layout: cards.Layout = "a4",
    language: Annotated[Language | None, Query()] = None,
) -> Response:
    """A PDF with a card for every code that is not used or cancelled yet."""
    batch = who.db.get(VoucherBatch, batch_id)
    if batch is None:
        raise AppError("not_found")
    chosen = language or who.language
    codes = list(
        who.db.scalars(
            _joined(User.username).where(Voucher.batch_id == batch.id, _status()["unused"]).order_by(Voucher.serial)
        )
    )
    if not codes:
        raise AppError("nothing_to_print")
    plan = who.db.get_one(Plan, batch.plan_id)
    own = settings.load(who.db, "vouchers", settings.VoucherSettings, who.tenant.id) or settings.VoucherSettings()
    before = None
    if batch.use_before:
        day = batch.use_before.astimezone(ZoneInfo(who.tenant.time_zone))
        before = i18n.text(chosen, "cards", "use_before", day=f"\u200e{day:%Y-%m-%d %H:%M}\u200e")
    look = cards.Look(
        organization=who.tenant.name,
        wifi=i18n.text(chosen, "cards", "wifi", name=own.wifi_name) if own.wifi_name else None,
        how=i18n.text(chosen, "cards", "how"),
        facts=_facts(plan, batch, chosen),
        use_before=before,
        logo=logo(who.db, who.tenant),
        right_to_left=chosen == "ar",
    )
    content = cards.make([cards.Card(c, _target(c, own.login_page)) for c in codes], look, layout)
    printed = select(User.id).where(User.username.in_(codes), User.kind == "voucher")
    who.db.execute(update(Voucher).where(Voucher.user_id.in_(printed)).values(printed_at=datetime.now(UTC)))
    return Response(
        content, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="vouchers.pdf"'}
    )


@router.get("/settings/vouchers", tags=["Settings"])
def read_settings(who: Viewer) -> CardSettings:
    found = settings.load(who.db, "vouchers", settings.VoucherSettings, who.tenant.id)
    return CardSettings(**found.model_dump()) if found else CardSettings()


Changer = Annotated[Caller, Depends(needs("plans.manage"), scope="function")]


@router.put("/settings/vouchers", tags=["Settings"])
def change_settings(data: CardSettings, who: Changer) -> CardSettings:
    before = read_settings(who).model_dump()
    new = settings.VoucherSettings(**data.model_dump())
    settings.save(who.db, "vouchers", new, who.tenant.id, who.admin.id)
    changes = difference(before, data.model_dump())
    record(who.db, who.actor, who.tenant.id, "settings.vouchers", "settings", None, None, changes)
    return data
