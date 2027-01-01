"""Closed days and days with other hours."""

from datetime import date, time
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Body, Depends
from pydantic import AfterValidator, BaseModel, Field, model_validator
from sqlalchemy import select, text

from ..core import calendars, reports
from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.models import CalendarException, Plan, Site
from .deps import Caller, needs
from .schemas import Done, Name, Shape

router = APIRouter(prefix="/calendar", tags=["Special days"])
Viewer = Annotated[Caller, Depends(needs("plans.view"), scope="function")]
Manager = Annotated[Caller, Depends(needs("plans.manage"), scope="function")]


def _near(value: date) -> date:
    if not 2000 <= value.year <= 2200:
        raise ValueError("too_far")
    return value


Day = Annotated[date, AfterValidator(_near)]


def _minute(value: time | None) -> time | None:
    return value and value.replace(second=0, microsecond=0, tzinfo=None)


class SpecialDay(Shape):
    """Without a site and a plan: for everybody. The most exact entry wins: plan and site, then plan, then site."""

    name: Name
    first_day: Day
    last_day: Day
    kind: Literal["closed", "other_hours"] = "closed"
    start_time: Annotated[time | None, AfterValidator(_minute)] = None
    end_time: Annotated[time | None, AfterValidator(_minute)] = None
    site_id: UUID | None = None
    plan_id: UUID | None = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.last_day < self.first_day:
            raise ValueError("ends_before_start")
        if self.kind == "other_hours" and (self.start_time is None or self.end_time is None):
            raise ValueError("hours_needed")
        if self.kind == "closed":
            self.start_time = self.end_time = None
        return self


class SpecialDayInfo(SpecialDay):
    id: UUID
    site: str | None
    plan: str | None


class SpecialDays(BaseModel):
    """`plans_with_hours`: only these plans are affected. Plans that are open at any time stay open."""

    items: list[SpecialDayInfo]
    plans_with_hours: list[str]


class Many(Shape):
    days: Annotated[list[SpecialDay], Field(min_length=1, max_length=calendars.MOST)]


class FoundDay(BaseModel):
    """`there`: an entry with the same name and days exists already."""

    name: str
    first_day: date
    last_day: date
    there: bool


def _show(who: Caller, row: CalendarException) -> SpecialDayInfo:
    site = who.db.get(Site, row.site_id) if row.site_id else None
    plan = who.db.get(Plan, row.plan_id) if row.plan_id else None
    return SpecialDayInfo(
        **{k: getattr(row, k) for k in SpecialDay.model_fields},
        id=row.id,
        site=site.name if site else None,
        plan=plan.name if plan else None,
    )


def _check(who: Caller, data: SpecialDay) -> None:
    if data.site_id and who.db.get(Site, data.site_id) is None:
        raise AppError("not_found", field="site_id")
    if data.plan_id:
        plan = who.db.get(Plan, data.plan_id)
        if plan is None or plan.archived_at:
            raise AppError("not_found", field="plan_id")


@router.get("")
def read(who: Viewer, past: bool = False) -> SpecialDays:
    query = select(CalendarException).order_by(CalendarException.first_day, CalendarException.name)
    if not past:
        query = query.where(CalendarException.last_day >= reports.today(who.tenant))
    names = who.db.scalars(
        text(
            "SELECT p.name FROM plans p WHERE p.archived_at IS NULL"
            " AND EXISTS (SELECT 1 FROM plan_hours h WHERE h.plan_id = p.id)"
            " ORDER BY p.priority"
        )
    )
    return SpecialDays(items=[_show(who, r) for r in who.db.scalars(query.limit(2000))], plans_with_hours=list(names))


@router.post("", status_code=201)
def create(data: Many, who: Manager) -> Done:
    """One day, or many from a calendar file. People who are online are disconnected when a closed day begins."""
    for day in data.days:
        _check(who, day)
        who.db.add(CalendarException(tenant_id=who.tenant.id, **day.model_dump()))
    who.db.flush()
    name = data.days[0].name if len(data.days) == 1 else None
    changes = {"days": {"from": None, "to": len(data.days)}}
    record(who.db, who.actor, who.tenant.id, "calendar.created", "calendar", None, name, changes)
    return Done()


@router.put("/{day_id}")
def change(day_id: UUID, data: SpecialDay, who: Manager) -> SpecialDayInfo:
    row = who.db.get(CalendarException, day_id)
    if row is None:
        raise AppError("not_found")
    _check(who, data)
    before = {k: str(getattr(row, k)) for k in SpecialDay.model_fields}
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    who.db.flush()
    after = {k: str(getattr(row, k)) for k in SpecialDay.model_fields}
    record(
        who.db, who.actor, who.tenant.id, "calendar.changed", "calendar", row.id, row.name, difference(before, after)
    )
    return _show(who, row)


@router.delete("/{day_id}")
def remove(day_id: UUID, who: Manager) -> Done:
    row = who.db.get(CalendarException, day_id)
    if row is None:
        raise AppError("not_found")
    who.db.delete(row)
    record(who.db, who.actor, who.tenant.id, "calendar.deleted", "calendar", row.id, row.name)
    return Done()


@router.post("/read-file")
def read_file(
    who: Manager, content: Annotated[bytes, Body(media_type="application/octet-stream", max_length=2_000_000)]
) -> list[FoundDay]:
    """Shows what is in a calendar file (.ics). Nothing is saved yet."""
    found = calendars.read(content, who.tenant.time_zone, reports.today(who.tenant))
    have = {
        (r.name, r.first_day, r.last_day)
        for r in who.db.execute(select(CalendarException.name, CalendarException.first_day, CalendarException.last_day))
    }
    return [
        FoundDay(
            name=e.name, first_day=e.first_day, last_day=e.last_day, there=(e.name, e.first_day, e.last_day) in have
        )
        for e in found
    ]
