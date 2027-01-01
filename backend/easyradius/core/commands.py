"""Disconnect, and change speed now: one request to a router, and what became of it."""

import logging
from datetime import UTC, datetime
from ipaddress import ip_address
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text, update
from sqlalchemy.orm import Session

from ..radius import brands
from ..radius.interface import Commanded, CommandResult, radius_server
from . import access, usage
from .errors import AppError
from .models import Device, DeviceCommand, Plan, User, UserOverride

log = logging.getLogger("easyradius.commands")
Outcome = Literal["done", "refused", "no_answer", "failed", "not_supported", "over"]


def _who(connection: Any, command: brands.Command) -> list[tuple[str, str]]:
    """How the router recognizes the connection, as its brand file asks for it."""
    mac = connection.callingstationid
    known = {
        "User-Name": connection.username,
        "Acct-Session-Id": connection.acctsessionid,
        "Framed-IP-Address": connection.framedipaddress,
        "NAS-IP-Address": connection.nasipaddress,
        "Calling-Station-Id": mac.upper().replace(":", "-") if mac else None,
    }
    found: list[tuple[str, str]] = []
    for name in command.identify:
        if (value := known[name]) in (None, ""):
            continue
        if name in ("Framed-IP-Address", "NAS-IP-Address") and ip_address(str(value)).version == 6:
            continue
        found.append((name, str(value)))
    return found


def _speed(
    db: Session, user_id: UUID | None, mode: str, definition: brands.Definition, profile: str, own: access.Speeds | None
) -> list[tuple[str, str]]:
    """The normal speed, the slow speed after the allowance, or a speed that an admin typed."""
    user = db.get(User, user_id) if user_id else None
    plan = db.get(Plan, user.plan_id) if user and user.plan_id else None
    limits = db.get(UserOverride, user.id) if user else None
    name = plan.name if plan else "-"
    if own is not None:
        down, up = own
    elif mode == "slow" and plan:
        (down, up), name = access.slow_speeds(plan, limits), f"{name} slow"
    else:
        down, up = access.speeds(plan, limits)
    if down is None and up is None:
        down = up = brands.NO_LIMIT  # an old limit stays in the router until it gets another number
    reply = definition.profiles()[profile].reply
    if own is not None:  # a group of the router has a fixed speed: a typed number would change nothing
        reply = brands.Reply(speed_limit=[i for i in reply.speed_limit if "bps" in i.value])
    return brands.answers(reply, down_kbps=down, up_kbps=up, plan_name=name)


def _connection(db: Session, number: int) -> Any:
    return db.execute(
        text(
            """SELECT r.radacctid, r.username, r.acctsessionid, host(r.framedipaddress) AS framedipaddress, r.user_id,
                 host(r.nasipaddress) AS nasipaddress, r.callingstationid, r.acctstoptime, r.speed_mode
               FROM radius.radacct r WHERE r.radacctid = :id"""
        ),
        {"id": number},
    ).one_or_none()


def _told(db: Session, number: int, mode: str) -> None:
    db.execute(text("SELECT radius.speed_changed(:id, :mode)"), {"id": number, "mode": mode})


def run(db: Session, command: DeviceCommand) -> Outcome:
    """Sends a command that is written down in the database. Saves its result; the caller commits."""
    device = db.get(Device, command.device_id)
    connection = _connection(db, command.radacctid)
    outcome: Outcome
    cause = None
    if device is None or connection is None or connection.acctstoptime is not None:
        outcome = "over"
    else:
        definition = access.brand_of(db, device.brand_key).definition
        outcome, cause = _send(db, command, device, definition, connection)
        if command.cause == "changed" and outcome in ("refused", "not_supported"):
            _told(db, connection.radacctid, connection.speed_mode)  # it will say the same the next time
    command.status, command.error_cause = outcome, cause
    command.attempts += 1
    command.finished_at = datetime.now(UTC)
    db.flush()
    return outcome


def _send(
    db: Session, command: DeviceCommand, device: Device, definition: brands.Definition, connection: Any
) -> tuple[Outcome, str | None]:
    profile = definition.profiles()[device.profile]
    how = definition.command_for(device.model)
    attributes = _who(connection, how)
    disconnect = command.kind == "disconnect"
    if (disconnect and not profile.can_disconnect) or (not disconnect and not profile.can_change_speed):
        return "not_supported", None
    mode = "normal"
    if not disconnect:
        own = (command.down_kbps, command.up_kbps) if command.cause == "admin" else None
        mode = "custom" if own else connection.speed_mode if command.cause == "changed" else command.cause
        speed = _speed(db, connection.user_id, mode, definition, device.profile, own)
        if not speed:
            return "not_supported", None
        attributes += speed
    try:
        sent = radius_server().send_command(
            "disconnect" if disconnect else "coa",
            str(device.address),
            device.coa_port or how.port,
            access.device_password(device),
            attributes,
        )
    except AppError as error:
        sent = Commanded(CommandResult.FAILED, error.technical or error.code)
    if sent.result is CommandResult.DONE and not disconnect:
        _told(db, connection.radacctid, mode)
    return sent.result.value, sent.cause


def run_waiting(db: Session, command_id: UUID) -> Outcome | None:
    """What the worker does. When an allowance asks for another speed and the router refuses, the connection is ended:
    the next sign-in has it. After a change by an admin it goes on with the old speed instead."""
    claimed = db.execute(
        update(DeviceCommand)
        .where(DeviceCommand.id == command_id, DeviceCommand.status == "pending")
        .values(status="sending")
        .returning(DeviceCommand.id)
    ).one_or_none()
    if claimed is None:
        return None
    command = db.get_one(DeviceCommand, command_id)
    db.refresh(command)
    outcome = run(db, command)
    if command.kind == "change_speed" and command.cause != "changed" and outcome in ("refused", "not_supported"):
        db.execute(text("SELECT radius.command(:s, 'disconnect', :c)"), {"s": command.radacctid, "c": "new_speed"})
    if outcome not in ("done", "over"):
        log.warning("command %s (%s, %s): %s %s", command.id, command.kind, command.cause, outcome, command.error_cause)
    return outcome


def by_admin(
    db: Session,
    tenant: UUID,
    admin: UUID,
    number: int,
    kind: Literal["disconnect", "change_speed"],
    speed: access.Speeds | None = None,
) -> tuple[DeviceCommand, Outcome]:
    """At once, while the admin waits for the result."""
    found = db.execute(
        text("SELECT device_id, user_id FROM radius.radacct WHERE radacctid = :id AND tenant_id = :t"),
        {"id": number, "t": tenant},
    ).one_or_none()
    if found is None or found.device_id is None:
        raise AppError("not_found")
    down, up = speed or (None, None)
    cause = "admin"
    if kind == "change_speed" and speed is None:  # back to the plan, which may be the slow speed by now
        now = usage.allowance(db, found.user_id) if found.user_id else None
        cause = "slow" if now and now.on_limit == "slow" and now.state != "ok" else "normal"
    command = DeviceCommand(
        tenant_id=tenant, device_id=found.device_id, radacctid=number, kind=kind, cause=cause,
        down_kbps=down, up_kbps=up, requested_by=admin, status="sending",
    )  # fmt: skip
    db.add(command)
    db.flush()
    return command, run(db, command)
