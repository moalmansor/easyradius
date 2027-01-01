"""Settings of the organization, sign-in safety, email and the web certificate."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, Body, Depends, Response
from pydantic import AfterValidator, BaseModel, Field, field_validator
from sqlalchemy import select

from ..core import crypto, files, ratelimit, settings, system, webcert
from ..core.audit import difference, record
from ..core.db import system_session
from ..core.errors import AppError
from ..core.models import MessageProvider
from ..messaging import email
from .deps import Caller, needs
from .schemas import Done, Email, Language, Name, Shape

router = APIRouter(tags=["Settings"])
Manager = Annotated[Caller, Depends(needs("settings.manage"), scope="function")]
Overview = Annotated[Caller, Depends(needs("dashboard.view"), scope="function")]
Certificates = Annotated[Caller, Depends(needs("certificates.manage"), scope="function")]
CertificatesAgain = Annotated[Caller, Depends(needs("certificates.manage", password_again=True), scope="function")]
_ZONES = frozenset(available_timezones())


def _zone(value: str) -> str:
    if value not in _ZONES:
        raise ValueError("unknown_time_zone")
    return value


class OrganizationSettings(Shape):
    name: Name
    time_zone: Annotated[str, AfterValidator(_zone)]
    default_language: Language
    digits: Literal["western", "arabic"]


class OrganizationInfo(OrganizationSettings):
    has_logo: bool


class ServerAddress(Shape):
    """Empty: the server finds its own address."""

    address: Annotated[str, Field(max_length=253, pattern=r"^[A-Za-z0-9]([A-Za-z0-9.:-]*[A-Za-z0-9])?$")] | None = None


class ServerInfo(ServerAddress):
    used: str


class EmailSettings(BaseModel):
    """`password_set` says that a password is stored; the password itself is never sent back."""

    configured: bool
    host: str = ""
    port: int = 587
    security: str = "starttls"
    username: str = ""
    from_address: str = ""
    from_name: str = "EasyRADIUS"
    password_set: bool = False
    last_test_at: datetime | None = None
    last_test_ok: bool | None = None


class EmailChange(email.SmtpSettings):
    """Leave out `password` to keep the stored one."""

    password: Annotated[str | None, Field(max_length=500)] = None

    @field_validator("host")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class EmailTest(Shape):
    to: Email


class CertificateInfo(BaseModel):
    mode: str
    name: str | None
    email: str | None
    answering: bool
    issuer: str | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    fingerprint: str | None = None
    names: list[str] = []


class CertificateChange(Shape):
    mode: Literal["self_signed", "upload", "lets_encrypt"]
    name: Annotated[str | None, Field(max_length=253, pattern=r"^[A-Za-z0-9.:-]+$")] = None
    email: Email | None = None
    certificate: Annotated[str | None, Field(max_length=100_000)] = None
    key: Annotated[str | None, Field(max_length=50_000)] = None


# ---------------------------------------------------------------- organization
@router.get("/settings/organization")
def organization(who: Manager) -> OrganizationInfo:
    given = {k: getattr(who.tenant, k) for k in OrganizationSettings.model_fields}
    return OrganizationInfo(**given, has_logo=who.tenant.logo_file_id is not None)


@router.get("/settings/organization/logo", response_class=Response)
def read_logo(who: Overview) -> Response:
    found = files.logo(who.db, who.tenant)
    if found is None:
        raise AppError("not_found")
    return Response(found, media_type="image/png")


@router.put("/settings/organization/logo")
def change_logo(
    who: Manager, content: Annotated[bytes, Body(media_type="application/octet-stream", max_length=3_000_000)]
) -> Done:
    """PNG, JPEG or WebP. Shown on vouchers, and later on the pages for guests."""
    files.set_logo(who.db, who.tenant, content)
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "logo")
    return Done()


@router.delete("/settings/organization/logo")
def remove_logo(who: Manager) -> Done:
    files.set_logo(who.db, who.tenant, None)
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "logo")
    return Done()


@router.get("/settings/server")
def read_server(who: Manager) -> ServerInfo:
    with system_session() as db:
        chosen = settings.load(db, "server", settings.Server)
        return ServerInfo(address=chosen.address if chosen else None, used=system.server_address(db))


@router.put("/settings/server")
def change_server(data: ServerAddress, who: Manager) -> ServerInfo:
    """The address that routers use to reach this server. It is written into all setup instructions."""
    before = read_server(who).address
    with system_session() as db:
        settings.save(db, "server", settings.Server(address=data.address), admin=who.admin.id)
    changes = difference({"address": before}, {"address": data.address})
    if changes:
        record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "server", None, changes)
    return read_server(who)


@router.patch("/settings/organization")
def change_organization(data: OrganizationSettings, who: Manager) -> OrganizationInfo:
    before = organization(who).model_dump(exclude={"has_logo"})
    for field, value in data.model_dump().items():
        setattr(who.tenant, field, value)
    changes = difference(before, data.model_dump())
    if changes:
        record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "organization", None, changes)
    return organization(who)


# ---------------------------------------------------------------- sign-in safety
@router.get("/settings/security")
def security(who: Manager) -> settings.SecuritySettings:
    return who.security


@router.patch("/settings/security")
def change_security(data: settings.SecuritySettings, who: Manager) -> settings.SecuritySettings:
    if data.require_two_factor and who.admin.totp_enabled_at is None:
        raise AppError("two_factor_yourself_first", field="require_two_factor")
    changes = difference(who.security.model_dump(), data.model_dump())
    settings.save(who.db, "security", data, who.tenant.id, who.admin.id)
    if changes:
        record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "security", None, changes)
    return data


# ---------------------------------------------------------------- email
@router.get("/settings/providers/email")
def email_settings(who: Manager) -> EmailSettings:
    found = email.provider(who.db, who.tenant.id)
    if found is None:
        return EmailSettings(configured=False)
    row, chosen, password = found
    return EmailSettings(
        configured=True,
        password_set=bool(password),
        last_test_at=row.last_test_at,
        last_test_ok=row.last_test_ok,
        **chosen.model_dump(),
    )


@router.put("/settings/providers/email")
def change_email(data: EmailChange, who: Manager) -> EmailSettings:
    before = email_settings(who)
    new: dict[str, Any] = data.model_dump(exclude={"password"})
    moved = before.configured and (new["host"] != before.host or new["username"] != before.username)
    if moved and data.password is None and before.password_set:
        # A stored password must not be sent to another server.
        raise AppError("email_password_again", field="password")
    row = who.db.scalar(select(MessageProvider).where(MessageProvider.channel == "email"))
    if row is None:
        row = MessageProvider(tenant_id=who.tenant.id, channel="email", provider_key="smtp", config=new)
        who.db.add(row)
        who.db.flush()
    row.config = new
    row.last_test_at = row.last_test_ok = None
    if data.password is not None:
        row.credentials_enc = crypto.encrypt(data.password.encode(), email.bound(row.id)) if data.password else None
    changes = difference(before.model_dump(), new)
    if data.password is not None:
        changes["password"] = {"from": None, "to": "•••"}
    record(who.db, who.actor, who.tenant.id, "settings.changed", "settings", "email", None, changes)
    who.db.flush()
    return email_settings(who)


@router.post("/settings/providers/email/test")
def test_email(data: EmailTest, who: Manager) -> Done:
    """Sends at once and waits, so the answer is the real one."""
    limit = str(who.admin.id)
    if ratelimit.tests_by_admin.blocked(limit):
        raise AppError("too_many_attempts")
    ratelimit.tests_by_admin.add(limit)
    found = email.provider(who.db, who.tenant.id)
    if found is None:
        raise AppError("email_not_set_up")
    row, chosen, password = found
    row.last_test_at = datetime.now(UTC)
    try:
        letter = email.compose("test", who.language, chosen, data.to, name=who.admin.name)
        email.send(chosen, password, letter)
    except AppError:
        row.last_test_ok = False
        who.db.commit()
        raise
    row.last_test_ok = True
    return Done()


# ---------------------------------------------------------------- certificate of the web page
@router.get("/certificates/web", tags=["Certificates"])
def web_certificate(who: Certificates) -> CertificateInfo:
    with system_session() as db:
        chosen = settings.load(db, "web_certificate", settings.WebCertificate) or settings.WebCertificate()
    found = webcert.shown(chosen.name)
    info = CertificateInfo(mode=chosen.mode, name=chosen.name, email=chosen.email, answering=found is not None)
    return info.model_copy(update=vars(found)) if found else info


@router.post("/certificates/web", tags=["Certificates"])
def change_web_certificate(data: CertificateChange, who: CertificatesAgain) -> CertificateInfo:
    """Tested first. If the web server does not show the new certificate, the old one comes back."""
    name = data.name.lower().rstrip(".") if data.name else None
    with system_session() as db:
        if data.mode == "upload":
            if not data.certificate or not data.key:
                raise AppError("certificate_missing", field="certificate" if not data.certificate else "key")
            webcert.use_upload(db, name, data.certificate, data.key)
        elif data.mode == "lets_encrypt":
            if not name:
                raise AppError("name_missing", field="name")
            webcert.use_lets_encrypt(db, name, data.email)
        else:
            webcert.use_self_signed(db, name)
    changes = {"mode": {"from": None, "to": data.mode}, "name": {"from": None, "to": name}}
    record(who.db, who.actor, who.tenant.id, "web_certificate.changed", "certificate", "web", name, changes)
    return web_certificate(who)
