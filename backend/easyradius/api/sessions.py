"""Who is online, every connection of the past, every sign-in, and the two buttons: disconnect and change speed."""

from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from ..core import commands, usage
from ..core.audit import record
from ..core.cards import shown
from ..core.errors import AppError
from ..core.models import DeviceCommand
from .deps import Caller, needs
from .schemas import Kbps, Moment, Search, Seconds, Shape, like
from .users import Changed, find

router = APIRouter(tags=["Live and history"])
Viewer = Annotated[Caller, Depends(needs("sessions.view"), scope="function")]
Controller = Annotated[Caller, Depends(needs("sessions.control"), scope="function")]
Helper = Annotated[Caller, Depends(needs("users.support"), scope="function")]
Number = Annotated[int, Field(ge=1, le=2**62)]
GB = 1_000_000_000

# The name that people know: the full name, a code as it is printed, or what was typed.
NAME = (
    """CASE WHEN u.kind = 'voucher' THEN u.username::text ELSE coalesce(nullif(u.full_name, ''), s.username, '') END"""
)
WORDS = """(coalesce(s.username, '') || ' ' || coalesce(u.full_name, '') || ' ' || coalesce(host(s.framedipaddress), '')
  || ' ' || coalesce(s.callingstationid, '') || ' ' || coalesce(d.name, '')) ILIKE :q"""
JOINED = """LEFT JOIN users u ON u.id = s.user_id LEFT JOIN devices d ON d.id = s.device_id
  LEFT JOIN sites l ON l.id = s.site_id LEFT JOIN brand_profiles p ON p.key = d.profile"""


class Connection(BaseModel):
    """`bytes_down` is what the person received. `ended` is empty while the connection is open."""

    id: int
    user_id: UUID | None
    name: str
    username: str | None
    kind: Literal["person", "voucher"] | None
    started: datetime
    ended: datetime | None
    seconds: int
    bytes_down: int
    bytes_up: int
    device_id: UUID | None
    device: str | None
    site: str | None
    ip: str | None
    mac: str | None
    speed: Literal["normal", "slow", "custom"]
    end: Literal["router", "restart", "silence"] | None
    cause: str | None
    can_disconnect: bool
    can_change_speed: bool


class Live(BaseModel):
    items: list[Connection]
    total: int


class History(BaseModel):
    items: list[Connection]
    more: str | None


class Login(BaseModel):
    at: datetime
    accepted: bool
    reason: str
    username: str | None
    user_id: UUID | None
    method: str | None
    mac: str | None
    device: str | None
    device_id: UUID | None
    site: str | None
    test: bool
    detail: str | None


class Logins(BaseModel):
    items: list[Login]
    more: str | None


class Result(BaseModel):
    """What the router said: done, refused, no_answer, failed, not_supported, or over (the connection had ended)."""

    result: commands.Outcome
    cause: str | None


class Speed(Shape):
    """A new speed for this connection only, or `normal: true` for the speed of the plan."""

    down_kbps: Kbps | None = None
    up_kbps: Kbps | None = None
    normal: bool = False

    @model_validator(mode="after")
    def _one(self) -> Self:
        if self.normal == bool(self.down_kbps or self.up_kbps) or (
            not self.normal and not (self.down_kbps and self.up_kbps)
        ):
            raise ValueError("speed_or_normal")
        return self


def _connection(r: Any) -> Connection:
    return Connection(
        id=r.radacctid, user_id=r.user_id, name=shown(r.name) if r.kind == "voucher" else r.name, username=r.username,
        kind=r.kind, started=r.acctstarttime, ended=r.acctstoptime, seconds=r.acctsessiontime or 0,
        bytes_down=r.acctoutputoctets or 0, bytes_up=r.acctinputoctets or 0, device_id=r.device_id, device=r.device,
        site=r.site, ip=r.ip, mac=r.callingstationid, speed=r.speed_mode, end=r.closed_by, cause=r.acctterminatecause,
        can_disconnect=bool(r.can_disconnect), can_change_speed=bool(r.can_change_speed),
    )  # fmt: skip


# The SQL of this page is put together from fixed pieces of our own code only. Everything that a person typed is a
# parameter (:q, :site, ...). So the scanner is told that these four places are fine (nosemgrep).
COLUMNS = f"""s.radacctid, s.user_id, {NAME} AS name, s.username, u.kind, s.acctstarttime, s.acctstoptime,
  s.acctsessiontime, s.acctoutputoctets, s.acctinputoctets, s.device_id, d.name AS device, l.name AS site,
  host(s.framedipaddress) AS ip, s.callingstationid, s.speed_mode, s.closed_by, s.acctterminatecause,
  p.can_disconnect, p.can_change_speed"""


@router.get("/sessions/live")
def live(
    who: Viewer,
    q: Search = "",
    site: UUID | None = None,
    device: UUID | None = None,
    user: UUID | None = None,
    sort: Literal["newest", "data"] = "newest",
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Live:
    """Everybody who is online now."""
    where = [
        "s.tenant_id = :t",
        "s.acctstoptime IS NULL",
        "radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds)",
    ]
    values: dict[str, Any] = {"t": who.tenant.id, "q": like(q), "site": site, "device": device, "user": user}
    if q.strip():
        where.append(WORDS)
    where += [f"s.{k}_id = :{k}" for k in ("site", "device", "user") if values[k]]
    order = {"newest": "s.acctstarttime DESC", "data": "s.acctinputoctets + s.acctoutputoctets DESC"}[sort]
    query = f"FROM radius.radacct s {JOINED} WHERE {' AND '.join(where)}"
    total = who.db.scalar(text(f"SELECT count(*) {query}"), values) or 0  # nosemgrep
    page = f"SELECT {COLUMNS} {query} ORDER BY {order}, s.radacctid DESC LIMIT :limit OFFSET :offset"
    rows = who.db.execute(
        text(page),  # nosemgrep
        {**values, "limit": limit, "offset": offset},
    )
    return Live(items=[_connection(r) for r in rows], total=total)


def _after(more: str | None) -> tuple[datetime | None, int]:
    if not more:
        return None, 0
    try:
        at, _, number = more.partition("_")
        found = datetime.fromisoformat(at), int(number)
        if found[0].tzinfo is None or not 0 <= found[1] < 2**63:
            raise ValueError
        return found
    except ValueError:
        raise AppError("invalid") from None


More = Annotated[str | None, Query(max_length=80)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/sessions/history")
def history(
    who: Viewer, q: Search = "", site: UUID | None = None, device: UUID | None = None, user: UUID | None = None,
    since: Moment | None = None, until: Moment | None = None, more: More = None, limit: Limit = 50,
) -> History:  # fmt: skip
    """Every connection, the newest first. `more` of one answer gives the next part."""
    at, number = _after(more)
    values: dict[str, Any] = {
        "t": who.tenant.id, "q": like(q), "site": site, "device": device, "user": user, "since": since, "until": until,
        "at": at, "number": number, "limit": limit + 1,
    }  # fmt: skip
    where = ["s.tenant_id = :t"] + [f"s.{k}_id = :{k}" for k in ("site", "device", "user") if values[k]]
    where += (
        [WORDS] * bool(q.strip())
        + ["s.acctstarttime >= :since"] * bool(since)
        + ["s.acctstarttime < :until"] * bool(until)
    )
    where += ["(s.acctstarttime, s.radacctid) < (:at, :number)"] * bool(at)
    rows = list(
        who.db.execute(
            text(  # nosemgrep
                f"SELECT {COLUMNS} FROM radius.sessions s {JOINED} WHERE {' AND '.join(where)}"  # noqa: S608
                " ORDER BY s.acctstarttime DESC, s.radacctid DESC LIMIT :limit"
            ),
            values,
        )
    )
    last = rows[limit - 1] if len(rows) > limit else None
    return History(
        items=[_connection(r) for r in rows[:limit]],
        more=f"{last.acctstarttime.isoformat()}_{last.radacctid}" if last else None,
    )


@router.get("/logins")
def logins(
    who: Viewer, q: Search = "", result: Literal["all", "failed", "ok"] = "all",
    reason: Annotated[str | None, Query(max_length=60, pattern=r"^[a-z0-9_]+$")] = None,
    site: UUID | None = None, device: UUID | None = None, user: UUID | None = None,
    since: Moment | None = None, until: Moment | None = None, more: More = None, limit: Limit = 50,
) -> Logins:  # fmt: skip
    """Every sign-in with its result, and why one failed."""
    at, number = _after(more)
    values: dict[str, Any] = {
        "t": who.tenant.id, "q": like(q), "site": site, "device": device, "user": user, "since": since, "until": until,
        "reason": reason, "at": at, "number": number, "limit": limit + 1,
    }  # fmt: skip
    where = ["e.tenant_id = :t"] + [f"e.{k}_id = :{k}" for k in ("site", "device", "user") if values[k]]
    if q.strip():
        where.append(
            "(coalesce(e.username, '') || ' ' || coalesce(u.full_name, '') || ' ' || coalesce(e.mac, '')) ILIKE :q"
        )
    if result != "all":
        # A failed try of the test page is no problem of a person. The dashboard doesn't count it either.
        where.append("e.accepted" if result == "ok" else "NOT e.accepted AND e.source = 'radius'")
    where += (
        ["e.reason_code = :reason"] * bool(reason) + ["e.at >= :since"] * bool(since) + ["e.at < :until"] * bool(until)
    )
    where += ["(e.at, e.id) < (:at, :number)"] * bool(at)
    rows = list(
        who.db.execute(
            text(  # nosemgrep
                "SELECT e.id, e.at, e.accepted, e.reason_code, e.username, e.user_id, e.method, e.mac, e.device_id,"  # noqa: S608 - fixed parts, values are parameters
                " d.name AS device, l.name AS site, e.source, e.technical_detail FROM radius.login_events e"
                " LEFT JOIN users u ON u.id = e.user_id LEFT JOIN devices d ON d.id = e.device_id"
                f" LEFT JOIN sites l ON l.id = e.site_id WHERE {' AND '.join(where)}"
                " ORDER BY e.at DESC, e.id DESC LIMIT :limit"
            ),
            values,
        )
    )
    last = rows[limit - 1] if len(rows) > limit else None
    return Logins(
        items=[
            Login(
                at=r.at,
                accepted=r.accepted,
                reason=r.reason_code,
                username=r.username,
                user_id=r.user_id,
                method=r.method,
                mac=r.mac,
                device=r.device,
                device_id=r.device_id,
                site=r.site,
                test=r.source == "test",
                detail=r.technical_detail,
            )
            for r in rows[:limit]
        ],
        more=f"{last.at.isoformat()}_{last.id}" if last else None,
    )


# ---------------------------------------------------------------- the two buttons
def _told(who: Caller, number: int, action: str, command: DeviceCommand, outcome: commands.Outcome) -> Result:
    row = who.db.execute(
        text("SELECT user_id, username FROM radius.radacct WHERE radacctid = :i AND tenant_id = :t"),
        {"i": number, "t": who.tenant.id},
    ).one()
    changes: dict[str, Any] = {"result": {"from": None, "to": outcome}}
    if command.down_kbps:
        changes["down_kbps"] = {"from": None, "to": command.down_kbps}
        changes["up_kbps"] = {"from": None, "to": command.up_kbps}
    record(who.db, who.actor, who.tenant.id, action, "user", row.user_id, row.username, changes)
    return Result(result=outcome, cause=command.error_cause)


@router.post("/sessions/{number}/disconnect")
def disconnect(number: Number, who: Controller) -> Result:
    """Ends one connection. The device may sign in again, unless the person is paused."""
    command, outcome = commands.by_admin(who.db, who.tenant.id, who.admin.id, number, "disconnect")
    return _told(who, number, "session.disconnect", command, outcome)


@router.post("/sessions/{number}/speed")
def change_speed(number: Number, data: Speed, who: Controller) -> Result:
    """For this connection only. At the next sign-in, the speed of the plan counts again."""
    speed = None if data.normal else (data.down_kbps, data.up_kbps)
    command, outcome = commands.by_admin(who.db, who.tenant.id, who.admin.id, number, "change_speed", speed)
    return _told(who, number, "session.speed", command, outcome)


# ---------------------------------------------------------------- one person
class Part(BaseModel):
    """`limit` is empty without a limit. `ends`: when it starts again; empty means never."""

    limit: int | None
    used: int
    extra: int
    period: Literal["day", "week", "month", "total"]
    ends: datetime | None


class Day(BaseModel):
    day: str
    bytes_down: int
    bytes_up: int
    seconds: int


class Usage(BaseModel):
    data: Part
    time: Part
    on_limit: Literal["block", "slow"]
    state: Literal["ok", "data", "time"]
    days: list[Day]


class Phone(BaseModel):
    mac: str
    first_seen: datetime
    last_seen: datetime
    online: bool


class MoreAllowance(Shape):
    bytes: Annotated[int, Field(ge=1_000_000, le=1_000 * GB)] | None = None
    seconds: Seconds | None = None

    @model_validator(mode="after")
    def _some(self) -> Self:
        if not (self.bytes or self.seconds):
            raise ValueError("nothing")
        return self


class Results(BaseModel):
    results: list[Result]


@router.get("/users/{user_id}/usage")
def read_usage(user_id: UUID, who: Viewer) -> Usage:
    """What is used and left in this period, and the last 30 days."""
    user = find(who, user_id)
    now = usage.allowance(who.db, user.id)
    rows = who.db.execute(
        text(
            """SELECT day::text, sum(bytes_out)::bigint AS bytes_down, sum(bytes_in)::bigint AS bytes_up,
                 sum(seconds)::bigint AS seconds
               FROM radius.usage_daily WHERE tenant_id = :t AND subject_id = :u
                 AND day > (now() AT TIME ZONE :z)::date - 30
               GROUP BY day ORDER BY day"""
        ),
        {"t": who.tenant.id, "u": user.id, "z": who.tenant.time_zone},
    )

    def part(p: usage.Part) -> Part:
        return Part(limit=p.limit, used=p.used, extra=p.extra, period=p.period, ends=p.ends)  # type: ignore[arg-type]

    return Usage(data=part(now.data), time=part(now.time), on_limit=now.on_limit, state=now.state,
                 days=[Day(**r) for r in rows.mappings()])  # fmt: skip


@router.get("/users/{user_id}/devices")
def read_devices(user_id: UUID, who: Viewer) -> list[Phone]:
    """The phones and computers that this person used, the last one first."""
    user = find(who, user_id)
    rows = who.db.execute(
        text(
            """SELECT c.mac::text, c.first_seen_at, c.last_seen_at, EXISTS (
                 SELECT 1 FROM radius.radacct s LEFT JOIN devices d ON d.id = s.device_id
                 WHERE s.user_id = c.user_id AND s.callingstationid = c.mac::text AND s.acctstoptime IS NULL
                   AND radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds)) AS online
               FROM client_devices c WHERE c.user_id = :u ORDER BY c.last_seen_at DESC LIMIT 50"""
        ),
        {"u": user.id},
    )
    return [Phone(mac=r.mac, first_seen=r.first_seen_at, last_seen=r.last_seen_at, online=r.online) for r in rows]


def _changed(row: Any) -> Changed:
    return Changed(id=row.id, changed=1, skipped=0, undo_until=row.undo_until)


@router.post("/users/{user_id}/add-allowance")
def add_allowance(user_id: UUID, data: MoreAllowance, who: Helper) -> Changed:
    """More data or time, until the allowance starts again. Can be taken back for 24 hours."""
    user = find(who, user_id)
    done = usage.add(who.db, who.tenant.id, who.admin.id, user.id, data=data.bytes or 0, seconds=data.seconds or 0)
    changes = {k: {"from": None, "to": v} for k, v in data.model_dump().items() if v}
    record(who.db, who.actor, who.tenant.id, "user.add_allowance", "user", user.id, user.username, changes)
    return _changed(done)


@router.post("/users/{user_id}/reset-usage")
def reset_usage(user_id: UUID, who: Helper) -> Changed:
    """This period starts again with nothing used. The reports keep the real usage."""
    user = find(who, user_id)
    done = usage.reset(who.db, who.tenant.id, who.admin.id, user.id)
    record(who.db, who.actor, who.tenant.id, "user.reset_usage", "user", user.id, user.username)
    return _changed(done)


@router.post("/users/{user_id}/disconnect")
def disconnect_user(user_id: UUID, who: Controller) -> Results:
    """Ends all connections of one person."""
    user = find(who, user_id)
    rows = who.db.scalars(
        text(
            """SELECT s.radacctid FROM radius.radacct s LEFT JOIN devices d ON d.id = s.device_id
               WHERE s.tenant_id = :t AND s.user_id = :u AND s.acctstoptime IS NULL
                 AND radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds) ORDER BY 1 LIMIT 10"""
        ),
        {"t": who.tenant.id, "u": user.id},
    ).all()
    return Results(results=[disconnect(number, who) for number in rows])
