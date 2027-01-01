"""Values that belong to the whole installation: the server's own login, set-up code, web address."""

import ipaddress
import re
import secrets
import socket
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..radius.interface import SystemLogin as Login
from ..radius.interface import radius_server
from . import crypto, settings, webcert
from .config import config
from .models import Secret, Tenant

USERNAME = "easyradius-self"


def secret(db: Session, name: str, make: object = None, tenant: UUID | None = None) -> str | None:
    row = db.scalar(select(Secret).where(Secret.name == name, Secret.tenant_id.is_not_distinct_from(tenant)))
    if row:
        return crypto.decrypt(row.value_enc, f"secrets.{name}.{tenant}").decode()
    if make is None:
        return None
    value = str(make)
    db.add(Secret(tenant_id=tenant, name=name, value_enc=crypto.encrypt(value.encode(), f"secrets.{name}.{tenant}")))
    db.flush()
    return value


def radius_login(db: Session) -> Login:
    password = secret(db, "radius.system_password", secrets.token_hex(24)) or ""
    shared = secret(db, "radius.system_secret", secrets.token_hex(16)) or ""
    if settings.load(db, "radius.system_login", settings.SystemLogin) is None:
        hashed = radius_server().password_hash(password)
        settings.save(db, "radius.system_login", settings.SystemLogin(username=USERNAME, password_hash=hashed))
        db.flush()
    return Login(USERNAME, password, shared)


def main_tenant(db: Session) -> Tenant:
    return db.scalars(select(Tenant).where(Tenant.slug == "main")).one()


def new_setup_code(db: Session) -> str:
    code = crypto.readable_code(3, 4)
    settings.save(db, "setup", settings.SetupState(code_hash=crypto.token_hash(code).hex()))
    return code


def server_address(db: Session) -> str:
    """What people type into a router: what the admin chose, then the settings of the server, then a guess."""
    chosen = settings.load(db, "server", settings.Server)
    found = (chosen.address if chosen else None) or config().server_address
    if found:
        return found
    return next(iter(webcert.own_addresses()), socket.gethostname())


def link_address(host: str, web_name: str | None) -> str:
    """The address for links in emails. The Host header is only used when it is really ours: otherwise
    someone could ask for a reset link that leads to their own server."""
    ours = [web_name, config().server_address, *webcert.own_addresses(), socket.gethostname().lower()]
    known = [name for name in ours if name]
    found = urlsplit(f"//{host}")
    if found.hostname in known:
        return f"https://{host}"
    first = known[0]
    return f"https://[{first}]" if ":" in first else f"https://{first}"


def host_allowed(host: str, web_name: str | None) -> bool:
    """Any plain IP address, or a name we know. A foreign name can be an attack (DNS rebinding)."""
    name = re.sub(r":\d+$", "", host.strip().lower()).strip("[]").rstrip(".")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return name in {
            "localhost",
            socket.gethostname().lower(),
            (web_name or "").lower(),
            (config().server_address or "").lower(),
            *config().allowed_hosts,
        }
    return True
