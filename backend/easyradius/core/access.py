"""Plans, routers and passwords: what the API, the command line and the worker do with them."""

import ipaddress
import logging
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from functools import cache
from uuid import UUID

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.orm import Session

from ..radius import brands
from ..radius.interface import radius_server
from . import crypto, helper, logins, settings
from .db import system_session
from .models import (
    Address,
    Alert,
    Brand,
    BrandProfile,
    BulkOperation,
    Device,
    Plan,
    UnknownDevice,
    User,
    UserCredential,
    UserOverride,
)

log = logging.getLogger("easyradius.access")
LOCK = 7_237_002
PLAN_ITEMS = text(
    "INSERT INTO app.plan_reply_items (plan_id, profile, part, position, attribute, value)"
    " VALUES (:owner, :profile, :part, :position, :attribute, :value)"
)
USER_ITEMS = text(
    "INSERT INTO app.user_reply_items (user_id, profile, part, position, attribute, value)"
    " VALUES (:owner, :profile, :part, :position, :attribute, :value)"
)


# ---------------------------------------------------------------- brands
def load_brands(db: Session) -> list[str]:
    """Copies the brand files into the database when they changed, and writes every answer again."""
    found, problems = brands.read_all()
    db.execute(select(func.pg_advisory_xact_lock(LOCK)))
    known = {b.key: b for b in db.scalars(select(Brand))}
    profiles = {p.key: p for p in db.scalars(select(BrandProfile))}
    changed = False
    for key, brand in found.items():
        row = known.get(key)
        if row and row.checksum.hex() == brand.checksum:
            continue
        changed = True
        if row is None:
            row = Brand(key=key)
            db.add(row)
        definition = brand.definition
        row.name, row.schema_version, row.sort_order = definition.name, definition.version, definition.order
        row.definition = brand.model_dump(mode="json", by_alias=True)
        row.checksum, row.source, row.loaded_at = bytes.fromhex(brand.checksum), brand.source, datetime.now(UTC)
        db.flush()
        for name, found_profile in definition.profiles().items():
            profile = profiles.get(name) or BrandProfile(key=name, brand_key=key)
            profile.vpn_looks_like_login = found_profile.router_login.vpn_looks_like_login
            profile.can_disconnect = found_profile.can_disconnect
            profile.can_change_speed = found_profile.can_change_speed
            profile.data_limit = [i.model_dump() for i in found_profile.reply.data_limit]
            db.merge(profile)
    db.flush()
    # A brand whose folder is gone stays while a router uses it.
    used = select(Device.brand_key)
    for key in set(known) - set(found):
        db.execute(delete(Brand).where(Brand.key == key, Brand.key.not_in(used)))
    if changed:
        for device in db.scalars(select(Device)):
            device.profile = brand_of(db, device.brand_key).definition.profile(device.model)
        for plan in db.scalars(select(Plan)):
            write_plan_answers(db, plan)
    return problems


@cache
def _parsed(_checksum: bytes, packed: str) -> brands.Brand:
    return brands.Brand.model_validate_json(packed)


def _brand(row: Brand) -> brands.Brand:
    import json

    return _parsed(row.checksum, json.dumps(row.definition))


def brand_of(db: Session, key: str) -> brands.Brand:
    return _brand(db.get_one(Brand, key))


def all_brands(db: Session) -> list[brands.Brand]:
    return [_brand(row) for row in db.scalars(select(Brand).order_by(Brand.sort_order, func.lower(Brand.name)))]


# ---------------------------------------------------------------- answers for the routers
Speeds = tuple[int | None, int | None]


def _write(db: Session, statement: object, owners: Iterable[tuple[UUID, dict[str, Speeds], str]]) -> None:
    """For each owner the normal answer, and the slow one when the plan slows down."""
    replies = {name: found.reply for brand in all_brands(db) for name, found in brand.definition.profiles().items()}
    rows = [
        {"owner": owner, "profile": profile, "part": part, "position": n, "attribute": attribute, "value": value}
        for owner, parts, name in owners
        for part, (down, up) in parts.items()
        for profile, reply in replies.items()
        for n, (attribute, value) in enumerate(
            brands.answers(reply, down_kbps=down, up_kbps=up, plan_name=name if part == "normal" else f"{name} slow")
        )
    ]
    if rows:
        db.execute(statement, rows)  # type: ignore[call-overload]


def _parts(plan: Plan | None, own: UserOverride | None) -> dict[str, Speeds]:
    parts = {"normal": speeds(plan, own)}
    if plan and plan.on_limit == "slow":
        parts["slow"] = slow_speeds(plan, own)
    return parts


def write_plan_answers(db: Session, plan: Plan) -> None:
    """In the same transaction as the change of the plan. Also for its members with limits of their own."""
    db.flush()
    db.execute(text("DELETE FROM app.plan_reply_items WHERE plan_id = :p"), {"p": plan.id})
    _write(db, PLAN_ITEMS, [(plan.id, _parts(plan, None), plan.name)])
    members = select(UserOverride.user_id).join(User, User.id == UserOverride.user_id).where(User.plan_id == plan.id)
    write_user_answers(db, list(db.scalars(members)))


def speeds(plan: Plan | None, own: UserOverride | None) -> Speeds:
    if own and "speed" in own.unlimited:
        return None, None
    down = (own.down_kbps if own else None) or (plan.down_kbps if plan else None)
    up = (own.up_kbps if own else None) or (plan.up_kbps if plan else None)
    return down, up


def slow_speeds(plan: Plan, own: UserOverride | None) -> Speeds:
    """After the allowance is used up. Never faster than the normal speed."""
    down, up = speeds(plan, own)
    return min(v for v in (plan.slow_down_kbps, down) if v), min(v for v in (plan.slow_up_kbps, up) if v)


def write_user_answers(db: Session, users: list[UUID]) -> None:
    """Only people with limits of their own have answers of their own; the rest uses the plan's."""
    if not users:
        return
    db.flush()
    db.execute(text("DELETE FROM app.user_reply_items WHERE user_id = ANY(:u)"), {"u": users})
    query = (
        select(UserOverride, Plan)
        .join(User, User.id == UserOverride.user_id)
        .outerjoin(Plan, Plan.id == User.plan_id)
        .where(UserOverride.user_id.in_(users))
    )
    _write(db, USER_ITEMS, [(own.user_id, _parts(p, own), p.name if p else "-") for own, p in db.execute(query)])


# ---------------------------------------------------------------- routers
def sync_devices() -> None:
    """Gives FreeRADIUS the complete list. Safe to repeat: the worker does it every minute, too."""
    with system_session() as db:
        rows = list(db.scalars(select(Device).where(Device.deleted_at.is_(None), Device.enabled)))
        devices = [
            {"id": str(d.id), "address": str(d.address), "secret": device_password(d), "older": d.allow_older}
            for d in rows
        ]
    helper.ask("devices_sync", timeout=30, devices=devices)


def new_device_password() -> str:
    """24 easy characters: more than 115 random bits."""
    return crypto.readable_code(1, 24)


def set_device_password(device: Device, password: str) -> None:
    device.secret_enc = crypto.encrypt(password.encode(), f"devices.{device.id}")


def device_password(device: Device) -> str:
    return crypto.decrypt(device.secret_enc, f"devices.{device.id}").decode()


def forget_unknown(db: Session, address: Address) -> None:
    db.execute(delete(UnknownDevice).where(UnknownDevice.address == address))


def read_device_problems(db: Session) -> None:
    """A router with a wrong password is only mentioned in the log of FreeRADIUS."""
    found: dict[str, str] = helper.ask("device_problems", timeout=10).get("password_wrong") or {}
    for device, when in found.items():
        at = datetime.fromisoformat(when)
        db.execute(
            update(Device)
            .where(
                Device.id == UUID(device),
                or_(Device.last_seen_at.is_(None), Device.last_seen_at < at),
                or_(Device.last_problem_at.is_(None), Device.last_problem_at < at),
            )
            .values(last_problem="password_wrong", last_problem_at=at)
        )


def is_public(address: Address) -> bool:
    """Reached over the internet, where the old way of RADIUS is not protected enough."""
    shared = ipaddress.ip_network("100.64.0.0/10")
    return address.is_global or (address.version == 4 and address in shared)


# ---------------------------------------------------------------- passwords of users
METHODS = {"nt": ("pap", "mschap"), "pbkdf2": ("pap",), "vpn": ("pap", "mschap", "chap")}


def credential_maker(db: Session, tenant: UUID) -> Callable[[tuple[UUID, str]], UserCredential]:
    """Company Wi-Fi, cable and VPN need one kind of hash. Guest pages alone can use a stronger one."""
    weak, key, server = settings.connections(db, tenant).needs_nt, _key(), radius_server()

    def make(person: tuple[UUID, str]) -> UserCredential:
        user, password = person
        if weak:
            return UserCredential(user_id=user, nt_hash_enc=logins.seal(logins.nt_hash(password), user, key))
        return UserCredential(user_id=user, pbkdf2_sha256=server.password_hash(password))

    return make


def set_password(db: Session, user: User, password: str) -> None:
    new = credential_maker(db, user.tenant_id)((user.id, password))
    row = db.get(UserCredential, user.id) or UserCredential(user_id=user.id)
    row.nt_hash_enc, row.pbkdf2_sha256, row.generated_secret_enc = new.nt_hash_enc, new.pbkdf2_sha256, None
    row.changed_at = datetime.now(UTC)
    db.add(row)


def set_vpn_password(db: Session, user: User, password: str) -> None:
    """Made by the system, so it may be kept readable (encrypted): old VPN devices (CHAP) need that."""
    row = db.get(UserCredential, user.id) or UserCredential(user_id=user.id)
    row.nt_hash_enc = row.pbkdf2_sha256 = None
    row.generated_secret_enc = logins.seal(password.encode(), user.id, _key())
    row.changed_at = datetime.now(UTC)
    db.add(row)


def _key() -> bytes:
    """Belongs to the installation, so it is read outside the session of one organization."""
    with system_session() as db:
        return logins.key(db)


def password_kind(row: UserCredential | None) -> str | None:
    if row is None:
        return None
    return "nt" if row.nt_hash_enc else "pbkdf2" if row.pbkdf2_sha256 else "vpn" if row.generated_secret_enc else None


def new_user_password() -> str:
    return crypto.readable_code(3, 4)


def give_plan(user: User, plan: Plan | None, now: datetime) -> None:
    """A plan with a validity decides the end. From the first login: written down at that login."""
    user.plan_id = plan.id if plan else None
    if plan and plan.valid_for_seconds and (plan.valid_from == "creation" or user.first_login_at):
        user.expires_at = now + timedelta(seconds=plan.valid_for_seconds)


def check_connections(db: Session, people: list[UUID]) -> None:
    """After a change: ends connections that are not allowed any more, and fits the speed to the allowance."""
    if people:
        db.flush()
        db.execute(text("SELECT radius.check_connections(:p)"), {"p": people})


# ---------------------------------------------------------------- every night
def purge_deleted(db: Session) -> None:
    """Undo ends after 24 hours. Then the rows go for good."""
    old = datetime.now(UTC) - timedelta(hours=24)
    for table in (User, Device):
        db.execute(delete(table).where(table.deleted_at < old))
    db.execute(delete(BulkOperation).where(BulkOperation.created_at < old))
    db.execute(delete(Alert).where(Alert.resolved_at < datetime.now(UTC) - timedelta(days=90)))
