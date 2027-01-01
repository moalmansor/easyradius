"""Settings with a fixed shape and a default in code, so an empty database works."""

from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Setting


class SecuritySettings(BaseModel):
    """Key `security`, one per organization."""

    require_two_factor: bool = False
    idle_minutes: Annotated[int, Field(ge=5, le=480)] = 30
    total_hours: Annotated[int, Field(ge=1, le=72)] = 12

    @model_validator(mode="after")
    def _order(self) -> Self:
        if self.idle_minutes > self.total_hours * 60:
            raise ValueError("idle_longer_than_total")
        return self


class Server(BaseModel):
    """Key `server`, for the whole installation."""

    address: str | None = None


class Connections(BaseModel):
    """Key `connections`, one per organization: how people connect here."""

    secure_wifi: bool = True
    guest_page: bool = True
    vpn: bool = False
    cable: bool = False

    @property
    def needs_nt(self) -> bool:
        """These ways check a password without sending it, and that works only with this kind of hash."""
        return self.secure_wifi or self.vpn or self.cable


class VoucherSettings(BaseModel):
    """Key `vouchers`, one per organization. The page where guests type the code, for the QR code."""

    login_page: str | None = None
    wifi_name: str | None = None


class SetupState(BaseModel):
    """Key `setup`, for the whole installation."""

    code_hash: str | None = None
    failures: int = 0


class SystemLogin(BaseModel):
    """Key `radius.system_login`. The password itself is in `secrets`."""

    username: str
    password_hash: str


class WebCertificate(BaseModel):
    """Key `web_certificate`."""

    mode: str = "self_signed"
    name: str | None = None
    email: str | None = None


def load[T: BaseModel](db: Session, key: str, shape: type[T], tenant: UUID | None = None) -> T | None:
    row = db.scalar(select(Setting).where(Setting.key == key, Setting.tenant_id.is_not_distinct_from(tenant)))
    return shape.model_validate(row.value) if row else None


def save(db: Session, key: str, value: BaseModel, tenant: UUID | None = None, admin: UUID | None = None) -> None:
    row = db.scalar(select(Setting).where(Setting.key == key, Setting.tenant_id.is_not_distinct_from(tenant)))
    if row is None:
        row = Setting(tenant_id=tenant, key=key)
        db.add(row)
    row.value = value.model_dump(mode="json")
    row.updated_by = admin


def connections(db: Session, tenant: UUID) -> Connections:
    return load(db, "connections", Connections, tenant) or Connections()


def security(db: Session, tenant: UUID | None) -> SecuritySettings:
    return load(db, "security", SecuritySettings, tenant) or SecuritySettings()
