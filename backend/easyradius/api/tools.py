"""Test a login, search everywhere, the setup wizard and the first steps."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text

from ..core import access, health, ratelimit, settings, system
from ..core.audit import difference, record
from ..core.cards import shown
from ..core.db import system_session
from ..core.errors import AppError
from ..core.models import Alert, Brand, Device, Plan, SetupStep, User, UserOverride, VoucherBatch
from ..radius.interface import radius_server
from .deps import Caller, needs
from .schemas import Done, Shape, like
from .users import online

router = APIRouter()
Viewer = Annotated[Caller, Depends(needs("dashboard.view"), scope="function")]
Tester = Annotated[Caller, Depends(needs("tools.use"), scope="function")]
Manager = Annotated[Caller, Depends(needs("settings.manage"), scope="function")]


# ---------------------------------------------------------------- test a login
class TestLogin(Shape):
    """Without `device_id`, the answer is checked for a router of an unknown brand."""

    username: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")]
    password: Annotated[str, Field(max_length=128, pattern=r"^[^\x00]*$")] = ""
    method: Literal["pap", "chap", "mschap"] = "pap"
    device_id: UUID | None = None


class SentValue(BaseModel):
    name: str
    value: str


class TestResult(BaseModel):
    """`sent`: what the router would get, in its own words."""

    accepted: bool
    reason: str
    username: str
    full_name: str | None
    user_id: UUID | None
    plan: str | None
    down_kbps: int | None
    up_kbps: int | None
    until: datetime | None
    sent: list[SentValue]


@router.post("/tools/test-login", tags=["Tools"])
def test_login(data: TestLogin, who: Tester) -> TestResult:
    """Asks the login service exactly as a router would. It changes nothing: no code is used up by a test."""
    if ratelimit.login_tests_by_admin.blocked(str(who.admin.id)):
        raise AppError("too_many_attempts")
    ratelimit.login_tests_by_admin.add(str(who.admin.id))
    device = who.db.get(Device, data.device_id) if data.device_id else None
    if data.device_id and (device is None or device.deleted_at):
        raise AppError("not_found", field="device_id")
    with system_session() as db:
        login = system.radius_login(db)
    subject = f"easyradius-test:{who.tenant.id}:{device.id if device else ''}"
    answer = radius_server().try_login(login.secret, subject, data.username, data.password, data.method)
    if answer is None:
        raise AppError("no_answer")
    record(who.db, who.actor, who.tenant.id, "tools.test_login", "user", None, data.username)
    return _explain(who, data, answer.accepted, answer.reason, answer.seconds)


def _explain(who: Caller, data: TestLogin, accepted: bool, reason: str, seconds: int | None) -> TestResult:
    name = data.username.strip()
    user = who.db.scalar(select(User).where(User.username == name, User.deleted_at.is_(None)))
    if user is None:
        name = name.replace("-", "").lower()
        query = select(User).where(User.username == name, User.kind == "voucher", User.deleted_at.is_(None))
        user = who.db.scalar(query)
    plan = who.db.get(Plan, user.plan_id) if user and user.plan_id else None
    own = who.db.get(UserOverride, user.id) if user else None
    down, up = access.speeds(plan, own)
    sent: list[SentValue] = []
    if accepted and user:
        profile = select(Device.profile).where(Device.id == data.device_id).scalar_subquery()
        rows = who.db.execute(
            text(
                """SELECT attribute, value FROM (
                  SELECT 1 AS first, position, attribute, value FROM user_reply_items
                    WHERE user_id = :u AND profile = :p
                  UNION ALL SELECT 2, position, attribute, value FROM plan_reply_items WHERE plan_id = :plan
                    AND profile = :p AND NOT :own) i ORDER BY first, position"""
            ),
            {
                "u": user.id,
                "plan": plan.id if plan else None,
                "own": own is not None,
                "p": who.db.scalar(select(profile)) or "other",
            },
        )
        sent = [SentValue(name=a, value=v) for a, v in rows]
    return TestResult(
        accepted=accepted,
        reason=reason,
        username=data.username,
        full_name=user.full_name if user else None,
        user_id=user.id if user and user.kind == "person" else None,
        plan=plan.name if plan else None,
        down_kbps=down,
        up_kbps=up,
        until=datetime.now(UTC) + timedelta(seconds=seconds) if accepted and seconds else None,
        sent=sent,
    )


# ---------------------------------------------------------------- search
class Found(BaseModel):
    kind: Literal["user", "voucher", "device", "plan", "session"]
    id: UUID | None
    title: str
    detail: str | None
    online: bool = False


@router.get("/search", tags=["Overview"])
def search(who: Viewer, q: Annotated[str, Query(min_length=1, max_length=100)]) -> list[Found]:
    """Users, vouchers, routers, plans, and who is online with this address. At most 5 of each."""
    q = q.replace("\0", "").strip()
    if not q:
        return []
    words, found = like(q), []
    if "users.view" in who.permissions:
        everything = (
            "(username::text || ' ' || coalesce(full_name,'') || ' ' || coalesce(email::text,'') || ' '"
            " || coalesce(phone,'') || ' ' || coalesce(reference_number,'')) ILIKE :q"
        )
        # Codes are printed as ABCD-EFGH and stored without the line.
        people = select(User, online()).where(
            User.deleted_at.is_(None),
            or_(
                text(everything).bindparams(q=words),
                (User.kind != "person") & User.username.ilike(like(q.replace("-", ""))),
            ),
        )
        for user, live in who.db.execute(people.order_by(User.kind, User.username).limit(5)):
            detail = user.username if user.full_name else user.email
            name = user.full_name or (user.username if user.kind == "person" else shown(user.username))
            kind: Literal["user", "voucher"] = "user" if user.kind == "person" else "voucher"
            found.append(Found(kind=kind, id=user.id, title=name, detail=detail, online=live))
    if "devices.view" in who.permissions:
        routers = select(Device, Brand.name).join(Brand, Brand.key == Device.brand_key).where(
            Device.deleted_at.is_(None), or_(Device.name.ilike(words), func.host(Device.address).ilike(words))
        )  # fmt: skip
        for device, brand in who.db.execute(routers.order_by(Device.name).limit(5)):
            found.append(Found(kind="device", id=device.id, title=device.name, detail=f"{brand} · {device.address}"))
    if "plans.view" in who.permissions:
        plans = select(Plan).where(Plan.archived_at.is_(None), Plan.name.ilike(words)).order_by(Plan.name).limit(5)
        found += [Found(kind="plan", id=p.id, title=p.name, detail=None) for p in who.db.scalars(plans)]
    if "users.view" in who.permissions:
        sessions = who.db.execute(
            text(
                """SELECT s.user_id, CASE WHEN u.kind = 'voucher' THEN upper(u.username::text)
                    ELSE coalesce(u.full_name, s.username, '') END, s.callingstationid,
                  host(s.framedipaddress), d.name
                FROM radius.radacct s LEFT JOIN users u ON u.id = s.user_id LEFT JOIN devices d ON d.id = s.device_id
                WHERE s.tenant_id = :t AND radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds)
                  AND (host(s.framedipaddress) LIKE :q OR s.callingstationid ILIKE :mac)
                ORDER BY s.acctstarttime DESC LIMIT 5"""
            ),
            {"t": who.tenant.id, "q": words, "mac": like(q.replace("-", ":"))},
        )
        for user_id, name, mac, ip, device in sessions:
            detail = " · ".join(v for v in (ip, mac, device) if v)
            found.append(Found(kind="session", id=user_id, title=name, detail=detail, online=True))
    return found


# ---------------------------------------------------------------- what needs attention
class Notice(BaseModel):
    id: UUID
    key: str
    subject: str
    severity: str
    detail: dict[str, Any]
    opened_at: datetime


class Numbers(BaseModel):
    users: int
    online: int
    failed_today: int
    routers: int
    routers_online: int


@router.get("/alerts", tags=["Overview"])
def read_alerts(who: Viewer) -> list[Notice]:
    rows = who.db.scalars(select(Alert).where(Alert.resolved_at.is_(None)).order_by(Alert.opened_at.desc()).limit(20))
    return [Notice(id=a.id, key=a.alert_key, subject=a.subject, severity=a.severity, detail=a.detail,
                   opened_at=a.opened_at) for a in rows]  # fmt: skip


@router.post("/alerts/{alert_id}/resolve", tags=["Overview"])
def resolve(alert_id: UUID, who: Tester) -> Done:
    alert = who.db.get(Alert, alert_id)
    if alert is None:
        raise AppError("not_found")
    alert.resolved_at = datetime.now(UTC)
    record(who.db, who.actor, who.tenant.id, "alert.resolved", "alert", alert.id, alert.alert_key)
    return Done()


@router.get("/dashboard", tags=["Overview"])
def dashboard(who: Viewer) -> Numbers:
    row = who.db.execute(
        text(
            """SELECT
              (SELECT count(*) FROM users WHERE kind = 'person' AND deleted_at IS NULL),
              (SELECT count(*) FROM radius.radacct s LEFT JOIN devices d ON d.id = s.device_id WHERE s.tenant_id = :t
                 AND radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds)),
              (SELECT count(*) FROM radius.login_events WHERE tenant_id = :t AND NOT accepted AND source = 'radius'
                 AND at >= date_trunc('day', now() AT TIME ZONE :z) AT TIME ZONE :z),
              (SELECT count(*) FROM devices WHERE deleted_at IS NULL),
              (SELECT count(*) FROM devices WHERE deleted_at IS NULL AND last_seen_at > now() - interval '15 minutes'
                 AND last_problem IS NULL)"""
        ),
        {"t": who.tenant.id, "z": who.tenant.time_zone},
    ).one()
    return Numbers(users=row[0], online=row[1], failed_today=row[2], routers=row[3], routers_online=row[4])


# ---------------------------------------------------------------- setup wizard
Step = Literal["organization", "users", "connections", "router", "plan", "test"]
STEPS: tuple[Step, ...] = ("organization", "users", "connections", "router", "plan", "test")
Item = Literal["device", "user", "test", "vouchers", "backups"]


class StepInfo(BaseModel):
    key: Step
    status: Literal["open", "done", "skipped"]


class Wizard(BaseModel):
    """`next`: where to continue. Nothing is left when it is empty."""

    steps: list[StepInfo]
    next: Step | None
    finished: bool


class StepChange(Shape):
    status: Literal["open", "done", "skipped"]


class SelfTest(BaseModel):
    key: str
    status: Literal["ok", "warning", "problem", "unknown"]
    detail: dict[str, Any]


class Finished(BaseModel):
    tests: list[SelfTest]
    ready: bool


class ChecklistItem(BaseModel):
    item: Item
    status: Literal["open", "done", "dismissed"]


class ItemChange(Shape):
    dismissed: bool


def _steps(who: Caller, kind: str) -> dict[str, str]:
    return {s.item: s.status for s in who.db.scalars(select(SetupStep).where(SetupStep.kind == kind))}


def _set_step(who: Caller, kind: str, item: str, status: str) -> None:
    who.db.merge(SetupStep(tenant_id=who.tenant.id, kind=kind, item=item, status=status, updated_at=datetime.now(UTC)))


def wizard_state(who: Caller) -> Wizard:
    found = _steps(who, "wizard")
    steps = [StepInfo(key=k, status=found.get(k, "open")) for k in STEPS]  # type: ignore[arg-type]
    finished = found.get("finish") == "done"
    return Wizard(steps=steps, next=next((s.key for s in steps if s.status == "open"), None), finished=finished)


@router.get("/setup/steps", tags=["Setup"])
def read_steps(who: Manager) -> Wizard:
    """Each step is saved by itself, so the wizard can be closed and continued on any device."""
    return wizard_state(who)


@router.put("/setup/steps/{step}", tags=["Setup"])
def save_step(step: Step, data: StepChange, who: Manager) -> Wizard:
    _set_step(who, "wizard", step, data.status)
    who.db.flush()
    return wizard_state(who)


@router.post("/setup/finish", tags=["Setup"])
def finish(who: Manager) -> Finished:
    """Gives everything to the login service once more, and tries it."""
    who.db.commit()
    access.sync_devices()
    with system_session() as db:
        found = health.run_all(db)
    wanted = ("services", "logins", "database", "web_certificate")
    tests = [SelfTest(key=k, status=found[k][0], detail=found[k][1]) for k in wanted]  # type: ignore[arg-type]
    routers = list(who.db.scalars(select(Device).where(Device.deleted_at.is_(None))))
    silent = [d.name for d in routers if d.last_seen_at is None or d.last_problem]
    tests.append(SelfTest(key="routers", status="warning" if silent or not routers else "ok",
                          detail={"silent": silent[:10], "count": len(routers)}))  # fmt: skip
    unsaid = [d.name for d in routers if d.when_server_down is None]
    tests.append(SelfTest(key="server_down", status="warning" if unsaid else "ok",
                          detail={"unsaid": unsaid[:10], "count": len(routers)}))  # fmt: skip
    plans = who.db.scalar(select(func.count()).select_from(Plan).where(Plan.archived_at.is_(None))) or 0
    tests.append(SelfTest(key="plans", status="ok" if plans else "warning", detail={"count": plans}))
    ready = all(t.status != "problem" for t in tests)
    if ready:
        _set_step(who, "wizard", "finish", "done")
        record(who.db, who.actor, who.tenant.id, "setup.finished", "settings")
    return Finished(tests=tests, ready=ready)


@router.post("/setup/restart", tags=["Setup"])
def restart(who: Manager) -> Wizard:
    """Goes through the steps again. Nothing that exists is changed or removed."""
    for key in STEPS:
        _set_step(who, "wizard", key, "open")
    who.db.flush()
    return wizard_state(who)


@router.get("/checklist", tags=["Setup"])
def checklist(who: Viewer) -> list[ChecklistItem]:
    """Ticks itself off from what is really there."""
    db = who.db
    real: dict[Item, Any] = {
        "device": select(Device.id).where(Device.deleted_at.is_(None), Device.last_seen_at.is_not(None)),
        "user": select(User.id).where(User.kind == "person", User.deleted_at.is_(None)),
        "test": text(
            "SELECT 1 FROM radius.login_events WHERE tenant_id = :t AND accepted"
            " AND at > now() - interval '400 days' LIMIT 1"
        ).bindparams(t=who.tenant.id),
        "vouchers": select(VoucherBatch.id),
        "backups": text("SELECT 1 FROM audit_log WHERE action = 'backup.created' LIMIT 1"),
    }
    kept = _steps(who, "checklist")
    return [
        ChecklistItem(item=k, status="done" if db.execute(q).first() else
                      "dismissed" if kept.get(k) == "skipped" else "open") for k, q in real.items()
    ]  # fmt: skip


@router.put("/checklist/{item}", tags=["Setup"])
def dismiss_item(item: Item, data: ItemChange, who: Manager) -> Done:
    _set_step(who, "checklist", item, "skipped" if data.dismissed else "open")
    return Done()


# ---------------------------------------------------------------- how people connect
class ConnectionSettings(Shape):
    secure_wifi: bool
    guest_page: bool
    vpn: bool
    cable: bool


class ConnectionInfo(ConnectionSettings):
    """`need_new_password`: people whose stored password can't work with these ways yet."""

    need_new_password: int


@router.get("/settings/connections", tags=["Settings"])
def read_connections(who: Viewer) -> ConnectionInfo:
    chosen = settings.connections(who.db, who.tenant.id)
    count = 0
    if chosen.needs_nt:
        count = who.db.scalar(
            text(
                "SELECT count(*) FROM user_credentials c JOIN users u ON u.id = c.user_id"
                " WHERE u.deleted_at IS NULL AND c.pbkdf2_sha256 IS NOT NULL"
            )
        ) or 0  # fmt: skip
    return ConnectionInfo(**chosen.model_dump(), need_new_password=count)


@router.put("/settings/connections", tags=["Settings"])
def change_connections(data: ConnectionSettings, who: Manager) -> ConnectionInfo:
    """Decides how new passwords are stored. Passwords that exist stay until they are changed."""
    before = settings.connections(who.db, who.tenant.id).model_dump()
    new = settings.Connections(**data.model_dump())
    settings.save(who.db, "connections", new, who.tenant.id, who.admin.id)
    changes = difference(before, data.model_dump())
    record(who.db, who.actor, who.tenant.id, "settings.connections", "settings", None, None, changes)
    who.db.flush()
    return read_connections(who)
