"""The signed-in admin's own account."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import delete, select

from ..core import crypto, passwords, totp
from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.models import AdminSession, RecoveryCode
from .deps import SignedIn, csrf_for
from .schemas import Code, Done, Language, Name, Password, Shape, Theme

router = APIRouter(prefix="/me", tags=["My account"])


class Organization(BaseModel):
    name: str
    time_zone: str
    default_language: str
    digits: str


class Me(BaseModel):
    id: UUID
    name: str
    email: str
    role: str
    language: str
    theme: str
    advanced_mode: bool
    two_factor: bool
    must_set_two_factor: bool
    permissions: list[str]
    organization: Organization
    csrf: str


class MeChange(Shape):
    name: Name | None = None
    language: Language | None = None
    theme: Theme | None = None
    advanced_mode: bool | None = None


class PasswordChange(Shape):
    current_password: Password
    password: Password


class TwoFactorStart(BaseModel):
    secret: str
    uri: str


class TwoFactorCode(Shape):
    code: Code


class RecoveryCodes(BaseModel):
    recovery_codes: list[str]


class SessionInfo(BaseModel):
    id: UUID
    ip: str | None
    user_agent: str | None
    last_seen_at: datetime
    created_at: datetime
    this_one: bool


def show(who: SignedIn) -> Me:
    return Me(
        id=who.admin.id,
        name=who.admin.name,
        email=who.admin.email,
        role=who.admin.role_key,
        language=who.admin.language,
        theme=who.admin.theme,
        advanced_mode=who.admin.advanced_mode,
        two_factor=who.admin.totp_enabled_at is not None,
        must_set_two_factor=who.must_set_two_factor,
        permissions=sorted(who.permissions),
        organization=Organization.model_validate(who.tenant, from_attributes=True),
        csrf=csrf_for(who.token),
    )


@router.get("")
def read(who: SignedIn) -> Me:
    return show(who)


@router.patch("")
def change(data: MeChange, who: SignedIn) -> Me:
    new = data.model_dump(exclude_none=True)
    if "name" in new and new["name"] != who.admin.name:
        changes = difference({"name": who.admin.name}, {"name": new["name"]})
        record(who.db, who.actor, who.tenant.id, "admin.changed", "admin", who.admin.id, new["name"], changes)
    for field, value in new.items():
        setattr(who.admin, field, value)
    return show(who)


@router.post("/password")
def change_password(data: PasswordChange, who: SignedIn) -> Done:
    """Signs out the other devices, not this one."""
    if not passwords.verify(data.current_password, who.admin.password_hash):
        raise AppError("wrong_password", field="current_password")
    passwords.check_policy(data.password, who.admin.name, who.admin.email)
    who.admin.password_hash = passwords.hash_password(data.password)
    who.db.execute(delete(AdminSession).where(AdminSession.admin_id == who.admin.id, AdminSession.id != who.session.id))
    record(who.db, who.actor, who.tenant.id, "password.changed", "admin", who.admin.id, who.admin.name)
    return Done()


def _bound(admin_id: UUID) -> str:
    return f"admins.totp_secret_enc.{admin_id}"


@router.post("/two-factor/start")
def start_two_factor(who: SignedIn) -> TwoFactorStart:
    if not who.password_was_typed():
        raise AppError("password_again")
    if who.admin.totp_enabled_at is not None:
        raise AppError("two_factor_is_on")
    secret = totp.new_secret()
    who.admin.totp_secret_enc = crypto.encrypt(secret, _bound(who.admin.id))
    return TwoFactorStart(secret=totp.base32(secret), uri=totp.uri(secret, who.admin.email))


@router.post("/two-factor")
def enable_two_factor(data: TwoFactorCode, who: SignedIn) -> RecoveryCodes:
    if not who.password_was_typed():
        raise AppError("password_again")
    if who.admin.totp_enabled_at is not None or who.admin.totp_secret_enc is None:
        raise AppError("two_factor_is_on" if who.admin.totp_enabled_at else "two_factor_not_started")
    secret = crypto.decrypt(who.admin.totp_secret_enc, _bound(who.admin.id))
    step = totp.matching_step(secret, data.code.replace(" ", ""), None)
    if step is None:
        raise AppError("wrong_code", field="code")
    who.admin.totp_enabled_at = datetime.now(UTC)
    who.admin.totp_last_step = step
    who.db.execute(delete(RecoveryCode).where(RecoveryCode.admin_id == who.admin.id))
    codes = [crypto.readable_code(2, 5) for _ in range(8)]
    who.db.add_all(RecoveryCode(admin_id=who.admin.id, code_hash=passwords.hash_password(c)) for c in codes)
    record(who.db, who.actor, who.tenant.id, "two_factor.on", "admin", who.admin.id, who.admin.name)
    return RecoveryCodes(recovery_codes=codes)


@router.delete("/two-factor")
def disable_two_factor(who: SignedIn) -> Done:
    if not who.password_was_typed():
        raise AppError("password_again")
    if who.security.require_two_factor:
        raise AppError("two_factor_required")
    who.admin.totp_enabled_at = who.admin.totp_secret_enc = who.admin.totp_last_step = None
    who.db.execute(delete(RecoveryCode).where(RecoveryCode.admin_id == who.admin.id))
    record(who.db, who.actor, who.tenant.id, "two_factor.off", "admin", who.admin.id, who.admin.name)
    return Done()


@router.get("/sessions")
def sessions(who: SignedIn) -> list[SessionInfo]:
    rows = who.db.scalars(
        select(AdminSession)
        .where(AdminSession.admin_id == who.admin.id, AdminSession.expires_at > datetime.now(UTC))
        .order_by(AdminSession.last_seen_at.desc())
    )
    return [
        SessionInfo(
            id=row.id,
            ip=str(row.ip) if row.ip else None,
            user_agent=row.user_agent,
            last_seen_at=row.last_seen_at,
            created_at=row.created_at,
            this_one=row.id == who.session.id,
        )
        for row in rows
    ]


@router.delete("/sessions/{session_id}")
def end_session(session_id: UUID, who: SignedIn) -> Done:
    row = who.db.get(AdminSession, session_id)
    if row is None or row.admin_id != who.admin.id:
        raise AppError("not_found")
    who.db.delete(row)
    record(who.db, who.actor, who.tenant.id, "session.ended", "admin", who.admin.id, who.admin.name)
    return Done()
