"""Who is asking, and may they? Every address uses one of these."""

import hmac
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..core import crypto, i18n, settings
from ..core.audit import Actor
from ..core.db import system_session
from ..core.errors import AppError
from ..core.models import Address, Admin, AdminSession, RolePermission, Tenant

COOKIE = "__Host-er_session"
PASSWORD_AGAIN = timedelta(minutes=5)  # for important changes
ROUTER_PASSWORDS = timedelta(minutes=15)  # so long router passwords stay visible after the admin typed theirs
SAFE = {"GET", "HEAD", "OPTIONS"}


def client_ip(request: Request) -> Address | None:
    try:
        return ip_address(request.client.host) if request.client else None
    except ValueError:
        return None


def language(request: Request) -> str:
    return i18n.choose(request.headers.get("x-language"), request.headers.get("accept-language"))


def csrf_for(token: str) -> str:
    """Bound to the session cookie, which scripts on other sites cannot read."""
    return hmac.new(token.encode(), b"csrf", "sha256").hexdigest()


def database() -> Iterator[Session]:
    with system_session() as db:
        yield db


Database = Annotated[Session, Depends(database, scope="function")]


@dataclass
class Caller:
    db: Session
    admin: Admin
    tenant: Tenant
    session: AdminSession
    permissions: frozenset[str]
    security: settings.SecuritySettings
    token: str
    language: str
    ip: Address | None

    @property
    def actor(self) -> Actor:
        return Actor("admin", f"{self.admin.name} ({self.admin.email})", self.admin.id, self.ip)

    @property
    def must_set_two_factor(self) -> bool:
        return self.security.require_two_factor and self.admin.totp_enabled_at is None

    def password_was_typed(self, within: timedelta = PASSWORD_AGAIN) -> bool:
        """In this session: at the sign-in, or later when the page asked again."""
        at = self.session.reauthenticated_at
        return at is not None and datetime.now(UTC) - at < within


def narrow(db: Session, tenant: UUID) -> None:
    """From here on, this session sees one organization only."""
    db.info["scope"] = (tenant, False)
    db.execute(
        text("SELECT set_config('app.tenant_id', :t, true), set_config('app.system', 'off', true)"),
        {"t": str(tenant)},
    )


def caller(request: Request, db: Database) -> Caller:
    token = request.cookies.get(COOKIE, "")
    found = db.execute(
        select(AdminSession, Admin)
        .join(Admin, Admin.id == AdminSession.admin_id)
        .where(AdminSession.token_hash == crypto.token_hash(token))
    ).first()
    if not token or found is None:
        raise AppError("not_signed_in")
    session, admin = found
    now = datetime.now(UTC)
    security = settings.security(db, admin.tenant_id)
    idle = now - session.last_seen_at > timedelta(minutes=security.idle_minutes)
    if idle or session.expires_at <= now or admin.disabled_at is not None or admin.tenant_id is None:
        db.delete(session)
        db.commit()
        raise AppError("not_signed_in")
    if request.method not in SAFE:
        given = crypto.token_hash(request.headers.get("x-csrf-token", ""))
        if not hmac.compare_digest(given, session.csrf_hash):
            raise AppError("csrf")
    if now - session.last_seen_at > timedelta(seconds=30) and "x-background" not in request.headers:
        session.last_seen_at = now
    given_rights = db.scalars(select(RolePermission.permission).where(RolePermission.role_key == admin.role_key))
    permissions = frozenset(given_rights)
    tenant = db.get_one(Tenant, admin.tenant_id)
    db.flush()
    narrow(db, tenant.id)
    return Caller(db, admin, tenant, session, permissions, security, token, language(request), client_ip(request))


SignedIn = Annotated[Caller, Depends(caller, scope="function")]


def needs(
    permission: str, *, password_again: bool = False, within: timedelta = PASSWORD_AGAIN
) -> Callable[[Caller], Caller]:
    def check(who: SignedIn) -> Caller:
        if who.must_set_two_factor:
            raise AppError("two_factor_first")
        if permission not in who.permissions:
            raise AppError("not_allowed")
        if password_again and not who.password_was_typed(within):
            raise AppError("password_again")
        return who

    return check


def start_session(
    db: Session, admin: Admin, request: Request, response: Response, *, password_typed: bool = True
) -> str:
    """Creates the session, sets the cookie, and returns the token."""
    now = datetime.now(UTC)
    security = settings.security(db, admin.tenant_id)
    token = crypto.new_token()
    db.add(
        AdminSession(
            admin_id=admin.id,
            token_hash=crypto.token_hash(token),
            csrf_hash=crypto.token_hash(csrf_for(token)),
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent", "")[:300],
            reauthenticated_at=now if password_typed else None,
            last_seen_at=now,
            expires_at=now + timedelta(hours=security.total_hours),
        )
    )
    admin.last_login_at = now
    admin.failed_logins = 0
    admin.locked_until = None
    db.flush()
    response.set_cookie(
        COOKIE,
        token,
        max_age=security.total_hours * 3600,
        secure=True,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return token
