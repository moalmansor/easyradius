"""People who can connect."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import ColumnElement, and_, delete, exists, func, or_, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql import column, table

from ..core import access, people
from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.models import BulkOperation, Device, Plan, User, UserCredential, UserOverride
from .deps import Caller, needs
from .schemas import Bytes, DevicesAtOnce, Done, Email, Kbps, Moment, Notes, Search, Seconds, Shape, Text, like

router = APIRouter(tags=["Users"])
Viewer = Annotated[Caller, Depends(needs("users.view"), scope="function")]
Manager = Annotated[Caller, Depends(needs("users.manage"), scope="function")]
Helper = Annotated[Caller, Depends(needs("users.support"), scope="function")]

# No spaces, and nothing that a router, a log or a directory reads in its own way.
Username = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[\w.@+\-]+$")
]
UserPassword = Annotated[str, Field(min_length=8, max_length=128, pattern=r"^[^\x00-\x1f\x7f]+$")]
Status = Literal["active", "paused", "disabled", "expired", "ending", "never", "online", "offline", "deleted"]
SOON = timedelta(days=7)
MANY = 10_000

radacct = table(
    "radacct", column("user_id"), column("acctstoptime"), column("acctupdatetime"), column("device_id"), schema="radius"
)  # fmt: skip


def online(user: Any = User.id) -> ColumnElement[bool]:
    """The same rule as at the sign-in: a report within three intervals and one minute."""
    interim = select(Device.interim_seconds).where(Device.id == radacct.c.device_id).scalar_subquery()
    live = func.radius.is_online(radacct.c.acctstoptime, radacct.c.acctupdatetime, interim)
    return exists(
        select(1).select_from(radacct).where(radacct.c.user_id == user, radacct.c.acctstoptime.is_(None), live)
    )


class Limits(Shape):
    """Empty means: as in the plan. Names in `unlimited` have no limit at all."""

    down_kbps: Kbps | None = None
    up_kbps: Kbps | None = None
    max_devices: DevicesAtOnce | None = None
    data_limit_bytes: Bytes | None = None
    time_limit_seconds: Seconds | None = None
    unlimited: Annotated[list[Literal["speed", "devices", "data", "time"]], Field(max_length=4)] = Field(
        default_factory=list
    )

    def empty(self) -> bool:
        return not any(self.model_dump().values())


class UserFields(Shape):
    full_name: Text | None = None
    email: Email | None = None
    phone: Text | None = None
    reference_number: Text | None = None
    plan_id: UUID | None = None
    expires_at: Moment | None = None
    notes: Notes | None = None


class UserNew(UserFields):
    """Without a password, the system makes one and shows it once."""

    username: Username
    password: UserPassword | None = None


class UserChange(UserFields):
    username: Username | None = None


class UserRow(BaseModel):
    id: UUID
    username: str
    full_name: str | None
    plan_id: UUID | None
    plan: str | None
    status: Literal["active", "paused", "disabled", "expired", "deleted"]
    online: bool
    expires_at: datetime | None
    last_login_at: datetime | None


class UserInfo(UserRow):
    email: str | None
    phone: str | None
    reference_number: str | None
    notes: str | None
    paused_until: datetime | None
    first_login_at: datetime | None
    created_at: datetime
    password_kind: Literal["nt", "pbkdf2", "vpn"] | None
    works_with: list[str]
    limits: Limits


class UserMade(BaseModel):
    """`password` is there only when the system made it, and only this once."""

    user: UserInfo
    password: str | None


class UserList(BaseModel):
    items: list[UserRow]
    total: int


class NewPassword(Shape):
    """Kind `vpn`: made by the system and kept readable for old VPN devices."""

    kind: Literal["normal", "vpn"] = "normal"
    password: UserPassword | None = None

    @model_validator(mode="after")
    def _made(self) -> Self:
        if self.kind == "vpn" and self.password:
            raise ValueError("vpn_password_is_made")
        return self


class MadePassword(BaseModel):
    password: str | None


class Extend(Shape):
    days: Annotated[int, Field(ge=1, le=3650)]


class Which(Shape):
    """The same choice as in the list. Needed to change all that match, not only one page."""

    q: str = Field(default="", max_length=100)
    status: Status | None = None
    plan: UUID | None = None


class Bulk(Shape):
    """`confirm` is the number of people on the button. If it is not the same any more, nothing happens."""

    action: people.Action
    ids: Annotated[list[UUID], Field(max_length=1000)] | None = None
    filter: Which | None = None
    confirm: Annotated[int, Field(ge=1, le=MANY)]
    plan_id: UUID | None = None
    until: Moment | None = None
    days: Annotated[int, Field(ge=1, le=3650)] | None = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if (self.ids is None) == (self.filter is None):
            raise ValueError("ids_or_filter")
        if self.action == "extend" and not self.days:
            raise ValueError("days_needed")
        if self.action == "move" and not self.plan_id:
            raise ValueError("plan_needed")
        return self


class Changed(BaseModel):
    """Keep `id`: it takes the change back for 24 hours. `skipped` had no end date to move."""

    id: UUID
    changed: int
    skipped: int
    undo_until: datetime


class LoginEvent(BaseModel):
    at: datetime
    accepted: bool
    reason: str
    method: str | None
    mac: str | None
    device: str | None
    test: bool


# ---------------------------------------------------------------- reading
def _conditions(q: str, status: Status | None, plan: UUID | None) -> list[ColumnElement[bool]]:
    now = func.now()
    live = and_(User.status == "active", or_(User.expires_at.is_(None), User.expires_at > now))
    found = [User.kind == "person", User.deleted_at.is_not(None) if status == "deleted" else User.deleted_at.is_(None)]
    if status == "deleted":
        found.append(User.deleted_at > now - text("interval '24 hours'"))
    if q.strip():
        everything = (
            "(username::text || ' ' || coalesce(full_name,'') || ' ' || coalesce(email::text,'') || ' '"
            " || coalesce(phone,'') || ' ' || coalesce(reference_number,'')) ILIKE :q"
        )
        found.append(text(everything).bindparams(q=like(q)))  # type: ignore[arg-type]
    if plan:
        found.append(User.plan_id == plan)
    match status:
        case "active":
            found.append(live)
        case "paused" | "disabled":
            found.append(User.status == status)
        case "expired":
            found.append(User.expires_at <= now)
        case "ending":
            found.append(and_(User.expires_at > now, User.expires_at <= now + text("interval '7 days'")))
        case "never":
            found.append(User.first_login_at.is_(None))
        case "online":
            found.append(online())
        case "offline":
            found.append(~online())
    return found


def state(u: User) -> Literal["active", "paused", "disabled", "expired", "deleted"]:
    now = datetime.now(UTC)
    if u.deleted_at:
        return "deleted"
    if u.status == "disabled":
        return "disabled"
    if u.status == "paused" and (u.paused_until is None or u.paused_until > now):
        return "paused"
    return "expired" if u.expires_at and u.expires_at <= now else "active"


def _row(u: User, plan: str | None, is_online: bool) -> dict[str, Any]:
    return {
        "id": u.id, "username": u.username, "full_name": u.full_name, "plan_id": u.plan_id, "plan": plan,
        "status": state(u), "online": is_online, "expires_at": u.expires_at, "last_login_at": u.last_login_at,
    }  # fmt: skip


@router.get("/users")
def read(
    who: Viewer,
    q: Search = "",
    status: Status | None = None,
    plan: UUID | None = None,
    sort: Literal["name", "-name", "last_login", "-last_login", "ends", "-ends", "-created"] = "name",
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> UserList:
    where = _conditions(q, status, plan)
    name = func.lower(func.coalesce(func.nullif(User.full_name, ""), User.username))
    by: dict[str, Any] = {"name": name, "last_login": User.last_login_at, "ends": User.expires_at, "created": User.id}
    chosen = by[sort.lstrip("-")]
    order = chosen.desc().nulls_last() if sort.startswith("-") else chosen.asc().nulls_last()
    query = (
        select(User, Plan.name, online())
        .outerjoin(Plan, Plan.id == User.plan_id)
        .where(*where)
        .order_by(order, User.id)
        .offset(offset)
        .limit(limit)
    )
    total = who.db.scalar(select(func.count()).select_from(User).where(*where)) or 0
    return UserList(items=[UserRow(**_row(u, p, o)) for u, p, o in who.db.execute(query)], total=total)


def find(who: Caller, user_id: UUID) -> User:
    user = who.db.get(User, user_id)
    if user is None or user.deleted_at or user.kind != "person":
        raise AppError("not_found")
    return user


def show(db: Session, user: User) -> UserInfo:
    plan = db.get(Plan, user.plan_id) if user.plan_id else None
    kind = access.password_kind(db.get(UserCredential, user.id))
    own = db.get(UserOverride, user.id)
    keys = ("email", "phone", "reference_number", "notes", "paused_until", "first_login_at", "created_at")
    return UserInfo(
        **_row(user, plan.name if plan else None, bool(db.scalar(select(online(user.id))))),
        **{k: getattr(user, k) for k in keys},
        password_kind=kind,  # type: ignore[arg-type]
        works_with=list(access.METHODS[kind]) if kind else [],
        limits=Limits(**{k: getattr(own, k) for k in Limits.model_fields}) if own else Limits(),
    )


@router.get("/users/{user_id}")
def read_one(user_id: UUID, who: Viewer) -> UserInfo:
    return show(who.db, find(who, user_id))


@router.get("/users/{user_id}/logins")
def read_logins(user_id: UUID, who: Viewer) -> list[LoginEvent]:
    """The last 20 sign-ins, with the reason when one failed."""
    user = find(who, user_id)
    rows = who.db.execute(
        text(
            """SELECT e.at, e.accepted, e.reason_code, e.method, e.mac, d.name, e.source
            FROM radius.login_events e LEFT JOIN app.devices d ON d.id = e.device_id AND d.tenant_id = e.tenant_id
            WHERE e.tenant_id = :t AND e.user_id = :u AND e.at > now() - interval '400 days'
            ORDER BY e.at DESC LIMIT 20"""
        ),
        {"t": who.tenant.id, "u": user.id},
    )
    return [LoginEvent(at=at, accepted=ok, reason=why, method=how, mac=mac, device=device, test=source == "test")
            for at, ok, why, how, mac, device, source in rows]  # fmt: skip


# ---------------------------------------------------------------- one person
def _plan(who: Caller, plan_id: UUID | None) -> Plan | None:
    if plan_id is None:
        return None
    plan = who.db.get(Plan, plan_id)
    if plan is None or plan.archived_at:
        raise AppError("not_found", field="plan_id")
    return plan


def _empty_to_none(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: None if v == "" else v for k, v in fields.items()}


@router.post("/users", status_code=201)
def create(data: UserNew, who: Manager) -> UserMade:
    """Without a plan in the request, the person gets the default plan."""
    plan = _plan(who, data.plan_id)
    if plan is None and "plan_id" not in data.model_fields_set:
        plan = who.db.scalar(select(Plan).where(Plan.is_default, Plan.archived_at.is_(None)))
    fields = _empty_to_none(data.model_dump(exclude={"password", "plan_id", "expires_at"}))
    user = User(tenant_id=who.tenant.id, **fields)
    who.db.add(user)
    people.flush_or_taken(who.db)
    who.db.refresh(user)
    access.give_plan(user, plan, datetime.now(UTC))
    if data.expires_at:
        user.expires_at = data.expires_at
    password = data.password or access.new_user_password()
    access.set_password(who.db, user, password)
    changes = difference({}, _seen(fields) | {"plan": plan.name if plan else None})
    record(who.db, who.actor, who.tenant.id, "user.created", "user", user.id, user.username, changes)
    return UserMade(user=show(who.db, user), password=None if data.password else password)


def _seen(fields: dict[str, Any]) -> dict[str, Any]:
    """The record of changes stays for long, so it names what changed without phone numbers and addresses."""
    return {
        k: "•••" if v and k in {"email", "phone", "notes"} else v.isoformat() if isinstance(v, datetime) else v
        for k, v in fields.items()
        if k != "plan_id"
    }


@router.patch("/users/{user_id}")
def change(user_id: UUID, data: UserChange, who: Manager) -> UserInfo:
    """Send only what changes."""
    user = find(who, user_id)
    given = _empty_to_none(data.model_dump(exclude_unset=True))
    if given.get("username", "") is None:
        given.pop("username")
    old_plan = who.db.get(Plan, user.plan_id) if user.plan_id else None
    before = _seen({k: getattr(user, k) for k in given})
    if "plan_id" in given and given.pop("plan_id") != user.plan_id:
        plan = _plan(who, data.plan_id)
        access.give_plan(user, plan, datetime.now(UTC))
        before["plan"], now_plan = old_plan.name if old_plan else None, plan.name if plan else None
    else:
        now_plan = before["plan"] = old_plan.name if old_plan else None
    for name, value in given.items():
        setattr(user, name, value)
    user.updated_at = datetime.now(UTC)
    people.flush_or_taken(who.db)
    access.write_user_answers(who.db, [user.id])
    access.check_connections(who.db, [user.id])
    changes = difference(before, _seen(given) | {"plan": now_plan})
    record(who.db, who.actor, who.tenant.id, "user.changed", "user", user.id, user.username, changes)
    return show(who.db, user)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: UUID, data: NewPassword, who: Helper) -> MadePassword:
    """The old password stops working at once."""
    user = find(who, user_id)
    password = data.password or access.new_user_password()
    if data.kind == "vpn":
        access.set_vpn_password(who.db, user, password)
    else:
        access.set_password(who.db, user, password)
    record(who.db, who.actor, who.tenant.id, "user.password_reset", "user", user.id, user.username)
    return MadePassword(password=None if data.password else password)


@router.post("/users/{user_id}/extend")
def extend(user_id: UUID, data: Extend, who: Helper) -> Changed:
    user = find(who, user_id)
    if user.expires_at is None:
        raise AppError("no_end_date")
    return _do(who, [user], Bulk(action="extend", ids=[user.id], confirm=1, days=data.days))


@router.put("/users/{user_id}/overrides")
def set_limits(user_id: UUID, data: Limits, who: Manager) -> UserInfo:
    """Limits for this person only. Empty fields follow the plan."""
    user = find(who, user_id)
    own = who.db.get(UserOverride, user.id)
    before = {k: getattr(own, k) for k in Limits.model_fields} if own else Limits().model_dump()
    if data.empty():
        who.db.execute(delete(UserOverride).where(UserOverride.user_id == user.id))
        who.db.expire_all()
    else:
        who.db.merge(UserOverride(user_id=user.id, updated_at=datetime.now(UTC), **data.model_dump()))
    who.db.flush()
    access.write_user_answers(who.db, [user.id])
    access.check_connections(who.db, [user.id])
    changes = difference(before, data.model_dump())
    record(who.db, who.actor, who.tenant.id, "user.limits", "user", user.id, user.username, changes)
    return show(who.db, user)


# ---------------------------------------------------------------- many people
def _do(who: Caller, users: list[User], data: Bulk) -> Changed:
    plan, now = _plan(who, data.plan_id), datetime.now(UTC)
    before = {}
    for user in users:
        if data.action == "extend" and user.expires_at is None:
            continue
        before[str(user.id)] = people.snapshot(user)
        people.change(user, data.action, now, plan=plan, until=data.until, days=data.days or 0)
    people.flush_or_taken(who.db)
    if data.action == "move":
        access.write_user_answers(who.db, [UUID(i) for i in before])
    access.check_connections(who.db, [UUID(i) for i in before])
    done = people.keep(who.db, who.tenant.id, who.admin.id, data.action, before)
    name = users[0].username if len(users) == 1 else None
    changes: dict[str, Any] = {"people": {"from": None, "to": len(before)}}
    values = {"plan": plan and plan.name, "until": data.until and data.until.isoformat(), "days": data.days}
    changes |= {k: {"from": None, "to": v} for k, v in values.items() if v}
    record(
        who.db, who.actor, who.tenant.id, f"user.{data.action}", "user", users[0].id if name else None, name, changes
    )
    assert done.undo_until is not None  # set by keep()
    return Changed(id=done.id, changed=len(before), skipped=len(users) - len(before), undo_until=done.undo_until)


@router.post("/users/bulk")
def bulk(data: Bulk, who: Manager) -> Changed:
    """For one person or for many: pause, enable, disable, delete, restore, move to a plan, set or move the end."""
    deleted = data.action == "restore"
    if data.ids is not None:
        query = select(User).where(
            User.id.in_(data.ids), User.kind == "person",
            User.deleted_at.is_not(None) if deleted else User.deleted_at.is_(None),
        )  # fmt: skip
    else:
        assert data.filter is not None  # checked by Bulk
        query = select(User).where(*_conditions(data.filter.q, data.filter.status, data.filter.plan)).limit(MANY + 1)
    users = list(who.db.scalars(query.with_for_update(of=User)))
    if not users:
        raise AppError("not_found")
    if len(users) != data.confirm:
        raise AppError("list_changed", count=len(users))
    return _do(who, users, data)


@router.post("/undo/{operation}")
def undo(operation: UUID, who: Helper) -> Done:
    """Takes back a change to one or many people. Possible for 24 hours."""
    row = who.db.get(BulkOperation, operation)
    if row and row.created_by != who.admin.id and "users.manage" not in who.permissions:
        raise AppError("not_allowed")
    done = people.undo(who.db, operation)
    changes = {"people": {"from": done.total, "to": None}}
    record(who.db, who.actor, who.tenant.id, "user.undo", "user", None, done.kind, changes)
    return Done()
