"""First set-up, sign-in, second step, and forgotten passwords."""

import json
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from cryptography.exceptions import InvalidTag
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..core import crypto, passwords, ratelimit, settings, system, totp
from ..core.audit import Actor, record
from ..core.errors import AppError
from ..core.models import Admin, AdminSession, OneTimeToken, RecoveryCode, Tenant
from ..jobs.app import queue_email
from .deps import COOKIE, Database, SignedIn, client_ip, csrf_for, language, start_session
from .schemas import Code, Done, Email, Language, Name, Password, Shape, Token

router = APIRouter()
HALF_COOKIE = "__Host-er_second_step"
HALF_SECONDS = 300
RESET_TIME = timedelta(minutes=30)
INVITE_TIME = timedelta(days=3)
SETUP_TRIES = 10


class SetupInfo(BaseModel):
    needed: bool


class Claim(Shape):
    setup_code: Code
    name: Name
    email: Email
    password: Password
    language: Language = "en"


class SignIn(Shape):
    email: Email
    password: Password


class SignInResult(BaseModel):
    second_factor_needed: bool = False
    csrf: str | None = None


class SecondStep(Shape):
    code: Code | None = None
    recovery_code: Code | None = None


class PasswordOnly(Shape):
    password: Password


class Forgot(Shape):
    email: Email


class Reset(Shape):
    token: Token
    password: Password


class TokenOnly(Shape):
    token: Token


class TokenInfo(BaseModel):
    purpose: str
    email: str
    name: str


# ---------------------------------------------------------------- first set-up
def _setup_needed(db: Session) -> bool:
    return db.scalar(select(func.count()).select_from(Admin)) == 0


@router.get("/setup", tags=["Setup"])
def setup_info(db: Database) -> SetupInfo:
    return SetupInfo(needed=_setup_needed(db))


@router.post("/setup/claim", tags=["Setup"])
def claim(data: Claim, request: Request, response: Response, db: Database) -> SignInResult:
    """Creates the first admin. The code from the installer stops strangers from doing it first."""
    db.execute(select(Tenant).where(Tenant.slug == "main").with_for_update())  # one at a time
    if not _setup_needed(db):
        raise AppError("already_set_up")
    state = settings.load(db, "setup", settings.SetupState) or settings.SetupState()
    given = crypto.token_hash(data.setup_code.lower().replace(" ", "-")).hex()
    if not state.code_hash or state.failures >= SETUP_TRIES or given != state.code_hash:
        state.failures += 1
        settings.save(db, "setup", state)
        db.commit()
        raise AppError("wrong_setup_code", field="setup_code")
    passwords.check_policy(data.password, data.name, data.email)
    tenant = system.main_tenant(db)
    admin = Admin(
        tenant_id=tenant.id,
        role_key="super_admin",
        name=data.name,
        email=data.email,
        password_hash=passwords.hash_password(data.password),
        language=data.language,
    )
    db.add(admin)
    settings.save(db, "setup", settings.SetupState())
    db.flush()
    actor = Actor("admin", f"{admin.name} ({admin.email})", admin.id, client_ip(request))
    record(db, actor, tenant.id, "setup.claimed", "admin", admin.id, admin.name)
    token = start_session(db, admin, request, response)
    return SignInResult(csrf=csrf_for(token))


# ---------------------------------------------------------------- sign-in
def _half_session(admin: Admin) -> str:
    content = json.dumps({"admin": str(admin.id), "until": time.time() + HALF_SECONDS})
    return urlsafe_b64encode(crypto.encrypt(content.encode(), "cookie.second_step")).decode()


def _from_half_session(value: str) -> UUID:
    try:
        content: dict[str, Any] = json.loads(crypto.decrypt(urlsafe_b64decode(value), "cookie.second_step"))
        if content["until"] > time.time():
            return UUID(content["admin"])
    except ValueError, KeyError, InvalidTag:
        pass
    raise AppError("second_step_expired")


def _failed(db: Session, admin: Admin, ip: object, reason: str) -> None:
    """Remembers the wrong try. Committed at once, because the request itself ends with an error."""
    admin.failed_logins += 1
    wait = ratelimit.wait_after(admin.failed_logins)
    admin.locked_until = datetime.now(UTC) + wait if wait else None
    actor = Actor("admin", f"{admin.name} ({admin.email})", admin.id, ip)  # type: ignore[arg-type]
    record(db, actor, admin.tenant_id, "login.failed", "admin", admin.id, admin.name, {"reason": reason})
    db.commit()


def _locked(admin: Admin) -> bool:
    return admin.locked_until is not None and admin.locked_until > datetime.now(UTC)


def _signed_in(db: Session, admin: Admin, request: Request) -> None:
    actor = Actor("admin", f"{admin.name} ({admin.email})", admin.id, client_ip(request))
    record(db, actor, admin.tenant_id, "login.ok", "admin", admin.id, admin.name)


@router.post("/auth/login", tags=["Sign-in"])
def login(data: SignIn, request: Request, response: Response, db: Database) -> SignInResult:
    address = str(client_ip(request))
    if ratelimit.sign_in_by_address.blocked(address):
        raise AppError("too_many_attempts")
    admin = db.scalar(select(Admin).where(Admin.email == data.email).with_for_update())
    unknown = data.email.casefold()
    if (admin and (_locked(admin) or admin.disabled_at)) or (
        not admin and ratelimit.sign_in_unknown_email.blocked(unknown)
    ):
        if admin and admin.disabled_at and not _locked(admin):
            passwords.verify(data.password, None)
            _failed(db, admin, client_ip(request), "disabled")
            raise AppError("wrong_sign_in")
        raise AppError("too_many_attempts")
    if not passwords.verify(data.password, admin.password_hash if admin else None):
        ratelimit.sign_in_by_address.add(address)
        if admin:
            _failed(db, admin, client_ip(request), "password")
        else:
            ratelimit.sign_in_unknown_email.add(unknown)
        raise AppError("wrong_sign_in")
    assert admin is not None
    assert admin.password_hash is not None
    if passwords.outdated(admin.password_hash):
        admin.password_hash = passwords.hash_password(data.password)
    if admin.totp_enabled_at is not None:
        response.set_cookie(
            HALF_COOKIE,
            _half_session(admin),
            max_age=HALF_SECONDS,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return SignInResult(second_factor_needed=True)
    _signed_in(db, admin, request)
    return SignInResult(csrf=csrf_for(start_session(db, admin, request, response)))


def _use_recovery_code(db: Session, admin: Admin, code: str) -> bool:
    given = code.lower().replace(" ", "-")
    for row in db.scalars(
        select(RecoveryCode).where(RecoveryCode.admin_id == admin.id, RecoveryCode.used_at.is_(None))
    ):
        if passwords.verify(given, row.code_hash):
            row.used_at = datetime.now(UTC)
            return True
    return False


@router.post("/auth/second-factor", tags=["Sign-in"])
def second_factor(data: SecondStep, request: Request, response: Response, db: Database) -> SignInResult:
    admin_id = _from_half_session(request.cookies.get(HALF_COOKIE, ""))
    admin = db.scalar(select(Admin).where(Admin.id == admin_id).with_for_update())
    if admin is None or admin.disabled_at or admin.totp_enabled_at is None or admin.totp_secret_enc is None:
        raise AppError("second_step_expired")
    if _locked(admin):
        raise AppError("too_many_attempts")
    if data.recovery_code:
        good = _use_recovery_code(db, admin, data.recovery_code)
    else:
        secret = crypto.decrypt(admin.totp_secret_enc, f"admins.totp_secret_enc.{admin.id}")
        step = totp.matching_step(secret, (data.code or "").replace(" ", ""), admin.totp_last_step)
        good = step is not None
        admin.totp_last_step = step or admin.totp_last_step
    if not good:
        _failed(db, admin, client_ip(request), "second_step")
        raise AppError("wrong_code", field="code")
    response.delete_cookie(HALF_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    _signed_in(db, admin, request)
    return SignInResult(csrf=csrf_for(start_session(db, admin, request, response)))


@router.post("/auth/logout", tags=["Sign-in"])
def logout(who: SignedIn, response: Response) -> Done:
    who.db.delete(who.session)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return Done()


@router.post("/auth/confirm-password", tags=["Sign-in"])
def confirm_password(data: PasswordOnly, who: SignedIn) -> Done:
    if _locked(who.admin):
        raise AppError("too_many_attempts")
    if not passwords.verify(data.password, who.admin.password_hash):
        _failed(who.db, who.admin, who.ip, "password_again")
        raise AppError("wrong_password", field="password")
    who.admin.failed_logins = 0
    who.session.reauthenticated_at = datetime.now(UTC)
    return Done()


# ---------------------------------------------------------------- links by email
def new_link(db: Session, admin: Admin, purpose: str, lifetime: timedelta) -> str:
    """Older links of the same kind stop working."""
    db.execute(delete(OneTimeToken).where(OneTimeToken.admin_id == admin.id, OneTimeToken.purpose == purpose))
    token = crypto.new_token()
    db.add(
        OneTimeToken(
            tenant_id=admin.tenant_id,
            purpose=purpose,
            admin_id=admin.id,
            token_hash=crypto.token_hash(token),
            expires_at=datetime.now(UTC) + lifetime,
        )
    )
    return token


def web_address(db: Session, request: Request) -> str:
    chosen = settings.load(db, "web_certificate", settings.WebCertificate)
    return system.link_address(request.headers.get("host", ""), chosen.name if chosen else None)


@router.post("/auth/forgot-password", tags=["Sign-in"])
def forgot_password(data: Forgot, request: Request, db: Database) -> Done:
    """The answer is always the same, so nobody can find out who has an account."""
    address, account = str(client_ip(request)), data.email.casefold()
    if ratelimit.email_by_address.blocked(address):
        raise AppError("too_many_attempts")
    ratelimit.email_by_address.add(address)
    admin = db.scalar(select(Admin).where(Admin.email == data.email, Admin.disabled_at.is_(None)))
    if admin and not ratelimit.email_by_account.blocked(account):
        ratelimit.email_by_account.add(account)
        token = new_link(db, admin, "admin_password_reset", RESET_TIME)
        link = f"{web_address(db, request)}/reset-password#{token}"
        queue_email(db, admin.tenant_id, "reset", language(request), admin.email, name=admin.name, link=link)
        actor = Actor("system", "EasyRADIUS", ip=client_ip(request))
        record(db, actor, admin.tenant_id, "password.reset_requested", "admin", admin.id, admin.name)
    return Done()


def _token(db: Session, token: str) -> tuple[OneTimeToken, Admin]:
    row = db.scalar(select(OneTimeToken).where(OneTimeToken.token_hash == crypto.token_hash(token)).with_for_update())
    if row is None or row.used_at or row.expires_at <= datetime.now(UTC) or row.admin_id is None:
        raise AppError("link_expired")
    if row.purpose not in {"admin_password_reset", "admin_invite"}:
        raise AppError("link_expired")
    admin = db.get(Admin, row.admin_id)
    if admin is None or admin.disabled_at:
        raise AppError("link_expired")
    return row, admin


@router.post("/auth/check-link", tags=["Sign-in"])
def check_link(data: TokenOnly, db: Database) -> TokenInfo:
    row, admin = _token(db, data.token)
    return TokenInfo(purpose=row.purpose, email=admin.email, name=admin.name)


@router.post("/auth/reset-password", tags=["Sign-in"])
def reset_password(data: Reset, request: Request, db: Database) -> Done:
    """Also used by invited admins to choose their first password. Signs out all devices."""
    row, admin = _token(db, data.token)
    passwords.check_policy(data.password, admin.name, admin.email)
    admin.password_hash = passwords.hash_password(data.password)
    admin.failed_logins, admin.locked_until = 0, None
    row.used_at = datetime.now(UTC)
    db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
    now = datetime.now(UTC)
    db.execute(
        update(OneTimeToken)
        .where(OneTimeToken.admin_id == admin.id, OneTimeToken.used_at.is_(None))
        .values(used_at=now)
    )
    actor = Actor("admin", f"{admin.name} ({admin.email})", admin.id, client_ip(request))
    record(db, actor, admin.tenant_id, "password.changed", "admin", admin.id, admin.name)
    return Done()
