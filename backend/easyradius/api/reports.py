"""The numbers on the first page, reports with files, and reports that come by email."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, text

from ..core import files, reports
from ..core.audit import record
from ..core.cards import shown
from ..core.errors import AppError
from ..core.models import Plan, ScheduledReport, Site
from ..messaging import email
from .deps import Caller, needs
from .schemas import Done, Email, Language, Shape

router = APIRouter()
Overview = Annotated[Caller, Depends(needs("dashboard.view"), scope="function")]
Viewer = Annotated[Caller, Depends(needs("reports.view"), scope="function")]
Scheduler = Annotated[Caller, Depends(needs("reports.schedule"), scope="function")]


# ---------------------------------------------------------------- first page
class Hour(BaseModel):
    hour: int
    bytes: int
    people: int


class Top(BaseModel):
    user_id: UUID | None
    kind: Literal["person", "voucher"] | None
    name: str
    bytes: int


class Numbers(BaseModel):
    """`hours`: today, hour by hour. `top`: who used the most today."""

    users: int
    online: int
    bytes_today: int
    bytes_yesterday: int
    failed_today: int
    routers: int
    routers_online: int
    hours: list[Hour]
    top: list[Top]


@router.get("/dashboard", tags=["Overview"])
def dashboard(who: Overview, site: UUID | None = None) -> Numbers:
    values = {"t": who.tenant.id, "z": who.tenant.time_zone, "site": site}
    row = (
        who.db.execute(
            text(
                """WITH day AS (SELECT date_trunc('day', now() AT TIME ZONE :z) AS start)
            SELECT
              (SELECT count(*) FROM users WHERE kind = 'person' AND deleted_at IS NULL) AS users,
              (SELECT count(*) FROM radius.radacct s LEFT JOIN devices d ON d.id = s.device_id
                 WHERE s.tenant_id = :t AND s.acctstoptime IS NULL
                 AND (cast(:site AS uuid) IS NULL OR s.site_id = :site)
                 AND radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds)) AS online,
              (SELECT coalesce(sum(bytes_in + bytes_out), 0)::bigint FROM radius.usage_daily WHERE tenant_id = :t
                 AND day = (SELECT start::date FROM day)
                 AND (cast(:site AS uuid) IS NULL OR site_id = :site)) AS bytes_today,
              (SELECT coalesce(sum(bytes_in + bytes_out), 0)::bigint FROM radius.usage_daily WHERE tenant_id = :t
                 AND day = (SELECT start::date - 1 FROM day)
                 AND (cast(:site AS uuid) IS NULL OR site_id = :site)) AS bytes_yesterday,
              (SELECT count(*) FROM radius.login_events WHERE tenant_id = :t AND NOT accepted AND source = 'radius'
                 AND (cast(:site AS uuid) IS NULL OR site_id = :site)
                 AND at >= (SELECT start FROM day) AT TIME ZONE :z) AS failed_today,
              (SELECT count(*) FROM devices WHERE deleted_at IS NULL
                 AND (cast(:site AS uuid) IS NULL OR site_id = :site)) AS routers,
              (SELECT count(*) FROM devices WHERE deleted_at IS NULL AND last_seen_at > now() - interval '15 minutes'
                 AND last_problem IS NULL AND (cast(:site AS uuid) IS NULL OR site_id = :site)) AS routers_online"""
            ),
            values,
        )
        .mappings()
        .one()
    )
    hours = who.db.execute(
        text(
            """SELECT extract(hour FROM hour_start AT TIME ZONE :z)::integer AS hour,
                 sum(bytes_in + bytes_out)::bigint AS bytes, count(DISTINCT subject_id) AS people
               FROM radius.usage_hourly WHERE tenant_id = :t AND (cast(:site AS uuid) IS NULL OR site_id = :site)
                 AND hour_start >= date_trunc('day', now() AT TIME ZONE :z) AT TIME ZONE :z GROUP BY 1 ORDER BY 1"""
        ),
        values,
    )
    top = who.db.execute(
        text(
            """SELECT g.user_id, u.kind,
                 coalesce(CASE WHEN u.kind = 'person' THEN nullif(u.full_name, '') END, u.username::text, '?') AS name,
                 g.bytes FROM (SELECT user_id, sum(bytes_in + bytes_out)::bigint AS bytes FROM radius.usage_daily
                   WHERE tenant_id = :t AND day = (now() AT TIME ZONE :z)::date
                     AND (cast(:site AS uuid) IS NULL OR site_id = :site)
                   GROUP BY user_id HAVING sum(bytes_in + bytes_out) > 0 ORDER BY 2 DESC LIMIT 5) g
               LEFT JOIN users u ON u.id = g.user_id ORDER BY g.bytes DESC"""
        ),
        values,
    )
    return Numbers(
        **row,
        hours=[Hour(**h) for h in hours.mappings()],
        top=[
            Top(user_id=r.user_id, kind=r.kind, name=shown(r.name) if r.kind == "voucher" else r.name, bytes=r.bytes)
            for r in top
        ],
    )


# ---------------------------------------------------------------- reports
class Column(BaseModel):
    key: str
    kind: reports.Kind


class Report(BaseModel):
    """`cut`: there is more than the page shows; the file has everything."""

    key: reports.Key
    first_day: date
    last_day: date
    columns: list[Column]
    rows: list[dict[str, Any]]
    cut: bool


DayQuery = Annotated[date | None, Query()]


def _filters(
    who: Caller, first: date | None, last: date | None, site: UUID | None, plan: UUID | None
) -> reports.Filters:
    """Without days: the last 7 days."""
    now = reports.today(who.tenant)
    last = last or now
    first = first or last - timedelta(days=6) if last.year > 1 else last
    if not 2000 <= first.year <= 2200 or not 2000 <= last.year <= 2200 or last < first:
        raise AppError("days_wrong", field="last_day")
    if (last - first).days > 1100:
        raise AppError("days_too_many", field="first_day")
    return reports.Filters(first, last, site, plan)


@router.get("/reports/{key}", tags=["Reports"])
def read(
    key: reports.Key, who: Viewer, first_day: DayQuery = None, last_day: DayQuery = None,
    site: UUID | None = None, plan: UUID | None = None,
) -> Report:  # fmt: skip
    chosen = _filters(who, first_day, last_day, site, plan)
    limit = 400 if key == "usage_day" else 100
    rows = reports.rows(who.db, who.tenant, key, chosen, 1200 if key == "usage_day" else limit + 1)
    columns = [Column(key=n, kind=k) for n, k in reports.COLUMNS[key]]
    cut = len(rows) > limit
    rows = rows[-limit:] if key == "usage_day" else rows[:limit]
    return Report(key=key, first_day=chosen.first_day, last_day=chosen.last_day, columns=columns, rows=rows, cut=cut)


@router.get("/reports/{key}/file", tags=["Reports"], response_class=Response)
def download(
    key: reports.Key, who: Viewer, form: reports.Format = "xlsx", first_day: DayQuery = None, last_day: DayQuery = None,
    site: UUID | None = None, plan: UUID | None = None,
) -> Response:  # fmt: skip
    chosen = _filters(who, first_day, last_day, site, plan)
    logo = files.logo(who.db, who.tenant) if form == "pdf" else None
    made, name = reports.make_file(who.db, who.tenant, key, chosen, form, who.language, logo)
    changes = {"format": {"from": None, "to": form}}
    record(who.db, who.actor, who.tenant.id, "report.downloaded", "report", key, None, changes)
    return Response(
        made, media_type=reports.MEDIA[form], headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )


# ---------------------------------------------------------------- by email
class Schedule(Shape):
    """`send_on`: 1 is Monday for weekly reports, or the day of the month for monthly ones."""

    report: reports.Key
    form: reports.Format = "pdf"
    frequency: Literal["daily", "weekly", "monthly"] = "weekly"
    send_on: Annotated[int, Field(ge=1, le=31)] = 1
    send_time: time = time(8)
    language: Language = "en"
    recipients: Annotated[list[Email], Field(min_length=1, max_length=20)]
    site_id: UUID | None = None
    plan_id: UUID | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def _day(self) -> Self:
        if self.frequency == "weekly" and self.send_on > 7:
            raise ValueError("weekday")
        self.send_time = self.send_time.replace(second=0, microsecond=0, tzinfo=None)
        self.recipients = list(dict.fromkeys(self.recipients))
        return self


class ScheduleInfo(Schedule):
    id: UUID
    next_run_at: datetime
    last_sent_at: datetime | None


def _show(r: ScheduledReport) -> ScheduleInfo:
    return ScheduleInfo.model_validate(
        {
            "id": r.id, "report": r.report_key, "form": r.format, "frequency": r.frequency, "send_on": r.send_on or 1,
            "send_time": r.send_time, "language": r.language, "recipients": r.recipients,
            "site_id": r.filters.get("site"),
            "plan_id": r.filters.get("plan"), "enabled": r.enabled, "next_run_at": r.next_run_at,
            "last_sent_at": r.last_sent_at,
        }
    )  # fmt: skip


def _fill(who: Caller, row: ScheduledReport, data: Schedule) -> None:
    if data.site_id and who.db.get(Site, data.site_id) is None:
        raise AppError("not_found", field="site_id")
    if data.plan_id and who.db.get(Plan, data.plan_id) is None:
        raise AppError("not_found", field="plan_id")
    row.report_key, row.format, row.frequency = data.report, data.form, data.frequency
    row.send_on = None if data.frequency == "daily" else data.send_on
    row.send_time, row.language, row.recipients, row.enabled = (
        data.send_time,
        data.language,
        data.recipients,
        data.enabled,
    )
    row.filters = {k: str(v) for k, v in (("site", data.site_id), ("plan", data.plan_id)) if v}
    row.next_run_at = reports.next_run(
        datetime.now(UTC),
        who.tenant.time_zone,
        data.frequency,
        data.send_on,
        data.send_time.hour,
        data.send_time.minute,
    )


def _find(who: Caller, report_id: UUID) -> ScheduledReport:
    row = who.db.get(ScheduledReport, report_id)
    if row is None:
        raise AppError("not_found")
    return row


@router.get("/scheduled-reports", tags=["Reports"])
def scheduled(who: Viewer) -> list[ScheduleInfo]:
    return [_show(r) for r in who.db.scalars(select(ScheduledReport).order_by(ScheduledReport.created_at))]


@router.post("/scheduled-reports", tags=["Reports"], status_code=201)
def schedule(data: Schedule, who: Scheduler) -> ScheduleInfo:
    """Sends a report by email every day, every week or every month."""
    if email.provider(who.db, who.tenant.id) is None:
        raise AppError("email_not_set_up")
    row = ScheduledReport(tenant_id=who.tenant.id, created_by=who.admin.id)
    _fill(who, row, data)
    who.db.add(row)
    who.db.flush()
    _note(who, "report.scheduled", row)
    return _show(row)


@router.put("/scheduled-reports/{report_id}", tags=["Reports"])
def change_schedule(report_id: UUID, data: Schedule, who: Scheduler) -> ScheduleInfo:
    row = _find(who, report_id)
    _fill(who, row, data)
    who.db.flush()
    _note(who, "report.schedule_changed", row)
    return _show(row)


@router.delete("/scheduled-reports/{report_id}", tags=["Reports"])
def remove_schedule(report_id: UUID, who: Scheduler) -> Done:
    row = _find(who, report_id)
    who.db.delete(row)
    _note(who, "report.schedule_deleted", row)
    return Done()


def _note(who: Caller, action: str, row: ScheduledReport) -> None:
    changes = {"frequency": {"from": None, "to": row.frequency}, "people": {"from": None, "to": len(row.recipients)}}
    record(who.db, who.actor, who.tenant.id, action, "report", row.id, row.report_key, changes)
