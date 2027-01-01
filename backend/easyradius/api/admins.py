"""Accounts of the people who manage the system."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from ..core.audit import difference, record
from ..core.errors import AppError
from ..core.models import Admin, AdminSession
from ..core.permissions import RANK
from ..jobs.app import queue_email
from ..messaging import email
from .auth import INVITE_TIME, RESET_TIME, new_link, web_address
from .deps import Caller, needs
from .schemas import Done, Email, Language, Name, Role, Shape

router = APIRouter(prefix="/admins", tags=["Admins"])
Manager = Annotated[Caller, Depends(needs("admins.manage"), scope="function")]
ManagerAgain = Annotated[Caller, Depends(needs("admins.manage", password_again=True), scope="function")]


class AdminInfo(BaseModel):
    id: UUID
    name: str
    email: str
    role: str
    two_factor: bool
    disabled: bool
    waiting: bool
    last_login_at: datetime | None


class AdminNew(Shape):
    name: Name
    email: Email
    role: Role
    language: Language = "en"


class AdminChange(Shape):
    name: Name | None = None
    email: Email | None = None
    role: Role | None = None
    disabled: bool | None = None


class AdminLink(BaseModel):
    """The link is shown once. `sent` says whether it was also sent by email."""

    admin: AdminInfo
    link: str
    sent: bool


def show(admin: Admin) -> AdminInfo:
    return AdminInfo(
        id=admin.id,
        name=admin.name,
        email=admin.email,
        role=admin.role_key,
        two_factor=admin.totp_enabled_at is not None,
        disabled=admin.disabled_at is not None,
        waiting=admin.password_hash is None,
        last_login_at=admin.last_login_at,
    )


def _find(who: Caller, admin_id: UUID) -> Admin:
    admin = who.db.get(Admin, admin_id, with_for_update=True)
    if admin is None:
        raise AppError("not_found")
    if RANK[admin.role_key] > RANK[who.admin.role_key]:
        raise AppError("role_too_high")
    return admin


def _email_free(who: Caller, address: str, but: UUID | None = None) -> None:
    """An address belongs to one admin on the whole server, so look with the database's own rule."""
    from ..core.db import system_session

    with system_session() as db:
        found = db.scalar(select(Admin.id).where(Admin.email == address))
    if found and found != but:
        raise AppError("email_in_use", field="email")


def _keep_one_super_admin(who: Caller, admin: Admin) -> None:
    who.db.execute(select(Admin.id).where(Admin.role_key == "super_admin").with_for_update())
    others = who.db.scalar(
        select(func.count())
        .select_from(Admin)
        .where(
            Admin.role_key == "super_admin",
            Admin.disabled_at.is_(None),
            Admin.password_hash.is_not(None),
            Admin.id != admin.id,
        )
    )
    if admin.role_key == "super_admin" and not others:
        raise AppError("last_super_admin")


@router.get("")
def read(who: Manager) -> list[AdminInfo]:
    return [show(a) for a in who.db.scalars(select(Admin).order_by(func.lower(Admin.name)))]


def _link(who: Caller, request: Request, admin: Admin) -> AdminLink:
    first = admin.password_hash is None
    purpose = "admin_invite" if first else "admin_password_reset"
    token = new_link(who.db, admin, purpose, INVITE_TIME if first else RESET_TIME)
    link = f"{web_address(who.db, request)}/{'welcome' if first else 'reset-password'}#{token}"
    sent = email.provider(who.db, who.tenant.id) is not None
    if sent:
        event = "invite" if first else "reset"
        queue_email(
            who.db, who.tenant.id, event, admin.language, admin.email,
            name=admin.name, link=link, organization=who.tenant.name,
        )  # fmt: skip
    return AdminLink(admin=show(admin), link=link, sent=sent)


@router.post("", status_code=201)
def create(data: AdminNew, request: Request, who: ManagerAgain) -> AdminLink:
    """The new admin chooses their own password through a link, so nobody else ever knows it."""
    _email_free(who, data.email)
    admin = Admin(tenant_id=who.tenant.id, role_key=data.role, name=data.name, email=data.email, language=data.language)
    who.db.add(admin)
    who.db.flush()
    changes = difference({}, data.model_dump(include={"name", "email", "role"}))
    record(who.db, who.actor, who.tenant.id, "admin.created", "admin", admin.id, admin.name, changes)
    return _link(who, request, admin)


@router.post("/{admin_id}/link")
def make_link(admin_id: UUID, request: Request, who: ManagerAgain) -> AdminLink:
    """A new invitation, or a link to choose a new password."""
    admin = _find(who, admin_id)
    if admin.disabled_at:
        raise AppError("admin_disabled")
    record(who.db, who.actor, who.tenant.id, "admin.link_made", "admin", admin.id, admin.name)
    return _link(who, request, admin)


@router.patch("/{admin_id}")
def change(admin_id: UUID, data: AdminChange, who: ManagerAgain) -> AdminInfo:
    admin = _find(who, admin_id)
    new = data.model_dump(exclude_none=True)
    if admin.id == who.admin.id and (new.get("disabled") or new.get("role", admin.role_key) != admin.role_key):
        raise AppError("not_yourself")
    if new.get("disabled") or new.get("role", "super_admin") != "super_admin":
        _keep_one_super_admin(who, admin)
    if "email" in new:
        _email_free(who, new["email"], admin.id)
    before = show(admin).model_dump()
    admin.name = new.get("name", admin.name)
    admin.email = new.get("email", admin.email)
    admin.role_key = new.get("role", admin.role_key)
    if "disabled" in new:
        admin.disabled_at = datetime.now(UTC) if new["disabled"] else None
    if admin.disabled_at or admin.role_key != before["role"]:
        who.db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
    changes = difference(before, new)
    record(who.db, who.actor, who.tenant.id, "admin.changed", "admin", admin.id, admin.name, changes)
    return show(admin)


@router.delete("/{admin_id}")
def remove(admin_id: UUID, who: ManagerAgain) -> Done:
    admin = _find(who, admin_id)
    if admin.id == who.admin.id:
        raise AppError("not_yourself")
    _keep_one_super_admin(who, admin)
    record(who.db, who.actor, who.tenant.id, "admin.deleted", "admin", admin.id, f"{admin.name} ({admin.email})")
    who.db.delete(admin)
    return Done()


@router.delete("/{admin_id}/two-factor")
def remove_two_factor(admin_id: UUID, who: ManagerAgain) -> AdminInfo:
    """For an admin who lost the phone and the recovery codes."""
    admin = _find(who, admin_id)
    admin.totp_enabled_at = admin.totp_secret_enc = admin.totp_last_step = None
    who.db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
    record(who.db, who.actor, who.tenant.id, "two_factor.off", "admin", admin.id, admin.name)
    return show(admin)
