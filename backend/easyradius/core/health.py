"""Looks after the server. Each check gives a state and a few values; the words live in the interface."""

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..radius.interface import LoginResult, radius_server
from . import settings, system, webcert
from .config import config
from .models import HealthCheck, Node

PATIENCE = 8  # seconds: right after a start, the web server can come up later than this check
# Older versions have known security holes (docs/decisions/0002-versions.md).
MINIMUM = {"freeradius": (3, 2, 11), "postgresql": (18, 7)}
STALE = timedelta(minutes=3)
Result = tuple[str, dict[str, Any]]


def _older(found: str | None, name: str) -> bool:
    if not found:
        return False
    parts = tuple(int(p) for p in found.split(" ")[0].split(".") if p.isdigit())
    return parts < MINIMUM[name]


def _radius(db: Session) -> dict[str, Result]:
    login = system.radius_login(db)
    server = radius_server()
    status = server.status(login)
    stopped = sorted(n for n, s in status.services.items() if s not in {"active", "activating", "reloading"})
    services: Result = ("problem", {"stopped": stopped}) if stopped else ("ok", {})
    if not status.services:
        services = ("unknown", {})
    if not status.answering:
        logins: Result = ("problem", {"reason": "no_answer"})
    elif server.test_login(login.username, login.password, login.secret) is not LoginResult.ACCEPTED:
        logins = ("problem", {"reason": "refused"})
    else:
        logins = ("ok", {})
    old = _older(status.version, "freeradius")
    return {
        "services": services,
        "logins": logins,
        "freeradius_version": ("problem" if old else "ok", {"version": status.version}),
    }


def _database(db: Session) -> Result:
    found = str(db.scalar(text("SHOW server_version")))
    size = db.scalar(text("SELECT pg_database_size(current_database())"))
    return ("problem" if _older(found, "postgresql") else "ok"), {"version": found, "bytes": size}


def _disk() -> Result:
    usage = shutil.disk_usage("/")
    percent = round(100 * usage.used / (usage.used + usage.free))
    state = "problem" if usage.free < 1_000_000_000 or percent >= 95 else "warning" if percent >= 85 else "ok"
    return state, {"percent": percent, "free_bytes": usage.free}


def _clock() -> Result:
    if config().in_docker or not shutil.which("timedatectl"):
        return "unknown", {}
    answer = subprocess.run(
        ["timedatectl", "show", "-p", "NTPSynchronized", "--value"],  # noqa: S607
        capture_output=True, text=True, timeout=10, check=False,
    ).stdout.strip()  # fmt: skip
    return ("ok" if answer == "yes" else "warning"), {}


def _certificate(db: Session) -> Result:
    chosen = settings.load(db, "web_certificate", settings.WebCertificate) or settings.WebCertificate()
    until = time.monotonic() + PATIENCE
    while (found := webcert.shown(chosen.name)) is None and time.monotonic() < until:
        time.sleep(1)
    if found is None:
        return "problem", {"reason": "no_answer"}
    left = found.valid_until - datetime.now(UTC)
    # Let's Encrypt certificates for plain addresses live only six days, so judge by the share that is left.
    share = left / (found.valid_until - found.valid_from)
    limit = 0.2 if chosen.mode == "lets_encrypt" else 0.03
    state = "problem" if left <= timedelta() else "warning" if share < limit else "ok"
    return state, {"valid_until": found.valid_until.isoformat(), "mode": chosen.mode}


def _node(db: Session, freeradius: str | None) -> Node:
    name = os.environ.get("ER_NODE_NAME") or socket.gethostname()
    node = db.scalar(select(Node).where(Node.role == "primary"))
    if node is None:
        node = Node(name=name, role="primary")
        db.add(node)
    addresses = webcert.own_addresses()
    node.name = name
    node.address = addresses[0] if addresses else "127.0.0.1"  # type: ignore[assignment]
    node.app_version = version("easyradius")
    node.freeradius_version = freeradius
    node.last_seen_at = datetime.now(UTC)
    db.flush()
    return node


def run_all(db: Session) -> dict[str, Result]:
    found = _radius(db)
    others: dict[str, Callable[[], Result]] = {
        "database": lambda: _database(db),
        "disk": _disk,
        "clock": _clock,
        "web_certificate": lambda: _certificate(db),
    }
    for key, check in others.items():
        try:
            found[key] = check()
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            found[key] = ("unknown", {"technical": str(error)[:300]})
    node = _node(db, found["freeradius_version"][1]["version"])
    for key, (state, detail) in found.items():
        row = {"node_id": node.id, "check_key": key, "subject": "", "status": state, "detail": detail}
        newer = {"status": state, "detail": detail, "checked_at": datetime.now(UTC)}
        db.execute(
            insert(HealthCheck)
            .values(**row, checked_at=datetime.now(UTC))
            .on_conflict_do_update(index_elements=["node_id", "check_key", "subject"], set_=newer)
        )
    return found
