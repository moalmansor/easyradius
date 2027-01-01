"""Builds the FreeRADIUS configuration, applies it through the helper, and keeps every version."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from ..radius.fr3.server import machine_has_ipv6
from ..radius.interface import Applied, ApplyResult, ServerOptions, radius_server
from . import crypto, logins, system
from .config import config
from .db import engine
from .errors import AppError
from .models import ConfigVersion

LOCK = 7_237_001  # one change at a time on this installation


@contextmanager
def _alone() -> Iterator[None]:
    """Held by a connection of its own, because a session can change connections when it commits."""
    with engine().connect() as connection:
        if not connection.scalar(text("SELECT pg_try_advisory_lock(:n)"), {"n": LOCK}):
            raise AppError("busy")
        connection.commit()
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:n)"), {"n": LOCK})


def _finish(db: Session, version: ConfigVersion, applied: Applied) -> None:
    version.test_output = applied.output[-4000:]
    if applied.result is ApplyResult.ACTIVE:
        db.execute(update(ConfigVersion).where(ConfigVersion.status == "active").values(status="superseded"))
        version.status = "active"
        version.activated_at = datetime.now(UTC)
    else:
        version.status = "rejected" if applied.result is ApplyResult.REJECTED else "rolled_back"
    db.commit()


def options(db: Session) -> ServerOptions:
    return ServerOptions(
        database_url=config().radius_database_url,
        system=system.radius_login(db),
        self_network=config().self_network,
        ipv6=machine_has_ipv6(),
        login_key=logins.key(db).hex(),
    )


def test(db: Session) -> Applied:
    """Builds the configuration and lets FreeRADIUS check it, without using it."""
    server = radius_server()
    return server.test_config(server.build_config(options(db)))


def apply(db: Session, reason: str, admin: UUID | None = None, *, force: bool = False) -> Applied:
    """Raises nothing for a bad configuration: the result says what happened, and the old one keeps running."""
    server = radius_server()
    chosen = options(db)
    db.commit()  # the login must be visible to FreeRADIUS before it is tested
    files = server.build_config(chosen)
    packed = json.dumps(files, sort_keys=True).encode()
    checksum = hashlib.sha256(packed).digest()
    with _alone():
        active = db.scalar(select(ConfigVersion).where(ConfigVersion.status == "active"))
        if active and active.checksum == checksum and not force:
            return Applied(ApplyResult.ACTIVE, "nothing to change")
        version = ConfigVersion(
            reason=reason,
            checksum=checksum,
            archive_enc=crypto.encrypt(packed, f"config_versions.{checksum.hex()}"),
            status="testing",
            created_by=admin,
        )
        db.add(version)
        db.commit()
        applied = server.apply(version.id, files, chosen.system)
        _finish(db, version, applied)
        return applied


def restore(db: Session, number: int | None, reason: str) -> Applied:
    """Goes back to an earlier version; without a number, to the one before the active one."""
    query = select(ConfigVersion).where(ConfigVersion.status == "superseded").order_by(ConfigVersion.id.desc())
    if number is not None:
        query = query.where(ConfigVersion.id == number)
    old = db.scalars(query.limit(1)).first()
    if old is None:
        raise AppError("not_found")
    files = json.loads(crypto.decrypt(old.archive_enc, f"config_versions.{old.checksum.hex()}"))
    chosen = options(db)
    db.commit()
    with _alone():
        version = ConfigVersion(reason=reason, checksum=old.checksum, archive_enc=old.archive_enc, status="testing")
        db.add(version)
        db.commit()
        applied = radius_server().apply(version.id, files, chosen.system)
        _finish(db, version, applied)
        return applied
