"""Plans: what members get."""

from datetime import UTC, datetime, time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from ..core import access
from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.models import Brand, Device, Plan, PlanHours, Tenant, User, VoucherBatch
from .deps import Caller, needs
from .schemas import Bytes, DevicesAtOnce, Done, Kbps, Name, Seconds, Shape, Text

router = APIRouter(prefix="/plans", tags=["Plans"])
Viewer = Annotated[Caller, Depends(needs("plans.view"), scope="function")]
Manager = Annotated[Caller, Depends(needs("plans.manage"), scope="function")]
DAY = 86400
Weekday = Annotated[int, Field(ge=1, le=7)]


class Hours(Shape):
    """Day 1 is Monday. An end before the start means: until the next morning. The same time means: all day."""

    weekdays: Annotated[list[Weekday], Field(min_length=1, max_length=7)]
    start: time
    end: time

    @field_validator("weekdays")
    @classmethod
    def _sorted(cls, value: list[int]) -> list[int]:
        return sorted(set(value))

    @field_validator("start", "end")
    @classmethod
    def _plain(cls, value: time) -> time:
        return value.replace(second=0, microsecond=0, tzinfo=None)


class PlanFields(Shape):
    """Leave a limit empty for “unlimited”."""

    description: Text | None = None
    down_kbps: Kbps | None = None
    up_kbps: Kbps | None = None
    max_devices: DevicesAtOnce | None = None
    data_limit_bytes: Bytes | None = None
    data_period: Literal["day", "week", "month", "total"] = "month"
    time_limit_seconds: Seconds | None = None
    time_period: Literal["day", "month", "total"] = "day"
    reset_day: Annotated[int, Field(ge=1, le=31)] = 1
    reset_weekday: Weekday = 1
    reset_hour: Annotated[int, Field(ge=0, le=23)] = 0
    on_limit: Literal["block", "slow"] = "block"
    slow_down_kbps: Kbps | None = None
    slow_up_kbps: Kbps | None = None
    valid_for_seconds: Seconds | None = None
    valid_from: Literal["first_login", "creation"] = "first_login"
    hours: Annotated[list[Hours], Field(max_length=14)] = Field(default_factory=list)


ALWAYS = {k for k, f in PlanFields.model_fields.items() if f.default is not None}  # never empty


def _slow_needs_speeds(data: PlanFields | Plan) -> None:
    """Checked after a change is put together with what was saved before."""
    if data.on_limit == "slow" and not (data.slow_down_kbps and data.slow_up_kbps):
        raise AppError("slow_speed_missing", field="slow_down_kbps" if not data.slow_down_kbps else "slow_up_kbps")


class PlanNew(PlanFields):
    name: Name
    template_key: Literal["staff", "students", "guests", "management", "unlimited"] | None = None
    is_default: bool = False


class PlanChange(PlanFields):
    name: Name | None = None


class PlanInfo(PlanFields):
    id: UUID
    name: str
    template_key: str | None
    is_default: bool
    users: int
    created_at: datetime


class Template(PlanFields):
    key: str


class Copy(Shape):
    name: Name


class Remove(Shape):
    """When people use the plan, say which plan they get instead."""

    move_to: UUID | None = None


class Support(BaseModel):
    brand: str
    name: str
    support: str
    disconnect: str
    change_speed: str
    routers: int


def _week(days: list[int], start: int, end: int) -> list[Hours]:
    return [Hours(weekdays=days, start=time(start), end=time(end))]


TEMPLATES = (
    Template(key="staff", down_kbps=50_000, up_kbps=20_000, max_devices=3),
    Template(key="students", down_kbps=10_000, up_kbps=5_000, max_devices=2, hours=_week([1, 2, 3, 4, 5, 6, 7], 7, 22)),
    Template(key="guests", down_kbps=5_000, up_kbps=2_000, max_devices=1, valid_for_seconds=DAY),
    Template(key="management", down_kbps=100_000, up_kbps=50_000, max_devices=5),
    Template(key="unlimited"),
)


def find(who: Caller, plan_id: UUID) -> Plan:
    plan = who.db.get(Plan, plan_id)
    if plan is None or plan.archived_at:
        raise AppError("not_found")
    return plan


def _hours(who: Caller, plan: Plan) -> list[Hours]:
    rows = who.db.scalars(select(PlanHours).where(PlanHours.plan_id == plan.id).order_by(PlanHours.start_time))
    return [Hours(weekdays=r.weekdays, start=r.start_time, end=r.end_time) for r in rows]


def _info(who: Caller, plan: Plan, users: int) -> PlanInfo:
    return PlanInfo(
        id=plan.id,
        name=plan.name,
        template_key=plan.template_key,
        is_default=plan.is_default,
        users=users,
        created_at=plan.created_at,
        hours=_hours(who, plan),
        **{
            k: v
            for k in PlanFields.model_fields
            if k != "hours" and ((v := getattr(plan, k)) is not None or k not in ALWAYS)
        },
    )


def _count(who: Caller, plan: Plan) -> int:
    query = select(func.count()).select_from(User).where(User.plan_id == plan.id, User.deleted_at.is_(None))
    return who.db.scalar(query) or 0


def _save(who: Caller, plan: Plan) -> None:
    """Names are unique; the database has the last word."""
    try:
        with who.db.begin_nested():
            who.db.flush()
    except IntegrityError as error:
        raise AppError("name_in_use", field="name") from error
    access.write_plan_answers(who.db, plan)


def _set_hours(who: Caller, plan: Plan, hours: list[Hours]) -> None:
    who.db.execute(delete(PlanHours).where(PlanHours.plan_id == plan.id))
    for h in hours:
        who.db.add(PlanHours(plan_id=plan.id, weekdays=h.weekdays, start_time=h.start, end_time=h.end))


def _make_default(who: Caller, plan: Plan) -> None:
    who.db.execute(update(Plan).where(Plan.is_default, Plan.id != plan.id).values(is_default=False))
    plan.is_default = True


def add_plan(who: Caller, data: PlanNew) -> Plan:
    """The name must be free before anything is written, so that the answer names the right field."""
    _slow_needs_speeds(data)
    # Two admins at the same moment: one waits for the other, so that each plan gets its own place in the list.
    who.db.execute(select(Tenant.id).where(Tenant.id == who.tenant.id).with_for_update(key_share=True))
    first = not who.db.scalar(select(Plan.id).where(Plan.archived_at.is_(None)).limit(1))
    place = (who.db.scalar(select(func.max(Plan.priority))) or 0) + 1
    fields = data.model_dump(exclude={"hours", "is_default"})
    with who.db.no_autoflush:
        taken = select(Plan.id).where(func.lower(Plan.name) == data.name.lower(), Plan.archived_at.is_(None))
        if who.db.scalar(taken):
            raise AppError("name_in_use", field="name")
    plan = Plan(tenant_id=who.tenant.id, priority=place, **fields)
    who.db.add(plan)
    who.db.flush()
    if data.is_default or first:
        _make_default(who, plan)
    _set_hours(who, plan, data.hours)
    access.write_plan_answers(who.db, plan)
    changes = difference({}, data.model_dump(mode="json", exclude_defaults=True))
    record(who.db, who.actor, who.tenant.id, "plan.created", "plan", plan.id, plan.name, changes)
    return plan


@router.get("")
def read(who: Viewer) -> list[PlanInfo]:
    counts = select(User.plan_id, func.count()).where(User.deleted_at.is_(None)).group_by(User.plan_id)
    users: dict[UUID | None, int] = dict(iter(who.db.execute(counts)))
    rows = who.db.scalars(select(Plan).where(Plan.archived_at.is_(None)).order_by(Plan.priority))
    return [_info(who, p, users.get(p.id, 0)) for p in rows]


@router.get("/templates")
def templates(who: Viewer) -> list[Template]:
    return list(TEMPLATES)


@router.post("", status_code=201)
def create(data: PlanNew, who: Manager) -> PlanInfo:
    return _info(who, add_plan(who, data), 0)


@router.get("/{plan_id}")
def read_one(plan_id: UUID, who: Viewer) -> PlanInfo:
    plan = find(who, plan_id)
    return _info(who, plan, _count(who, plan))


@router.patch("/{plan_id}")
def change(plan_id: UUID, data: PlanChange, who: Manager) -> PlanInfo:
    """Send only what changes. New limits are used at the next sign-in."""
    plan = find(who, plan_id)
    before = _info(who, plan, 0).model_dump(mode="json")
    given = data.model_dump(exclude_unset=True, exclude={"hours"})
    if given.get("name", plan.name) is None:
        given.pop("name")
    for name, value in given.items():
        if value is not None or name not in ALWAYS:
            setattr(plan, name, value)
    _slow_needs_speeds(plan)
    if "hours" in data.model_fields_set:
        _set_hours(who, plan, data.hours)
    plan.updated_at = datetime.now(UTC)
    _save(who, plan)
    who.db.flush()
    after = {k: v for k, v in _info(who, plan, 0).model_dump(mode="json").items() if k in data.model_fields_set}
    record(who.db, who.actor, who.tenant.id, "plan.changed", "plan", plan.id, plan.name, difference(before, after))
    return _info(who, plan, _count(who, plan))


@router.post("/{plan_id}/default")
def make_default(plan_id: UUID, who: Manager) -> Done:
    """New users get this plan when nobody chooses another one."""
    plan = find(who, plan_id)
    _make_default(who, plan)
    record(who.db, who.actor, who.tenant.id, "plan.default", "plan", plan.id, plan.name)
    return Done()


@router.post("/{plan_id}/duplicate", status_code=201)
def duplicate(plan_id: UUID, data: Copy, who: Manager) -> PlanInfo:
    plan = find(who, plan_id)
    copied = _info(who, plan, 0).model_dump(include=set(PlanFields.model_fields) | {"template_key"})
    return _info(who, add_plan(who, PlanNew(name=data.name, **copied)), 0)


@router.post("/{plan_id}/remove")
def remove(plan_id: UUID, data: Remove, who: Manager) -> Done:
    plan = find(who, plan_id)
    if plan.is_default:
        raise AppError("default_plan")
    if data.move_to is None:
        batches = select(VoucherBatch.id).where(VoucherBatch.plan_id == plan.id)
        if _count(who, plan) or who.db.scalar(batches.limit(1)):
            raise AppError("plan_in_use", field="move_to", count=_count(who, plan))
    else:
        other = find(who, data.move_to)
        if other.id == plan.id:
            raise AppError("plan_in_use", field="move_to", count=_count(who, plan))
        members = update(User).where(User.plan_id == plan.id).values(plan_id=other.id).returning(User.id)
        moved = list(who.db.scalars(members))
        who.db.execute(update(VoucherBatch).where(VoucherBatch.plan_id == plan.id).values(plan_id=other.id))
        access.write_user_answers(who.db, moved)
        access.check_connections(who.db, moved)
    plan.archived_at = datetime.now(UTC)
    record(who.db, who.actor, who.tenant.id, "plan.deleted", "plan", plan.id, plan.name)
    return Done()


@router.get("/{plan_id}/device-support")
def device_support(plan_id: UUID, who: Viewer) -> list[Support]:
    """What the routers in use here do with the speed of a plan."""
    find(who, plan_id)
    rows = who.db.execute(
        select(Brand, Device.model, func.count())
        .join(Device, Device.brand_key == Brand.key)
        .where(Device.deleted_at.is_(None))
        .group_by(Brand.key, Device.model)
        .order_by(Brand.sort_order)
    )
    found = []
    for row, model, count in rows:
        definition = access.brand_of(who.db, row.key).definition
        chosen = definition.model(model)
        name = chosen.name if chosen else definition.name
        can = definition.abilities(model)
        found.append(
            Support(
                brand=row.key,
                name=name,
                support=can["speed_limit"].support,
                disconnect=can["disconnect"].support,
                change_speed=can["change_speed_now"].support,
                routers=count,
            )
        )
    return found
