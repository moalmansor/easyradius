"""Tables of Phase 1. The reference is docs/data-model.sql; the migrations create them."""

from datetime import datetime
from ipaddress import IPv4Address, IPv6Address
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, LargeBinary, MetaData, SmallInteger, text
from sqlalchemy.dialects.postgresql import CITEXT, INET, JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Json = dict[str, Any]
Address = IPv4Address | IPv6Address
_NOW = text("now()")
_UUID = text("uuidv7()")


class Base(DeclarativeBase):
    metadata = MetaData(schema="app")
    type_annotation_map = {  # noqa: RUF012
        datetime: TIMESTAMP(timezone=True),
        Json: JSONB,
        bytes: LargeBinary,
        Address: INET,
    }


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    name: Mapped[str]
    slug: Mapped[str] = mapped_column(CITEXT)
    time_zone: Mapped[str]
    default_language: Mapped[str]
    guest_language: Mapped[str]
    message_language: Mapped[str]
    digits: Mapped[str]


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_key: Mapped[str] = mapped_column(primary_key=True)
    permission: Mapped[str] = mapped_column(primary_key=True)


class Admin(Base):
    __tablename__ = "admins"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None] = mapped_column(ForeignKey("app.tenants.id"))
    role_key: Mapped[str]
    name: Mapped[str]
    email: Mapped[str] = mapped_column(CITEXT)
    password_hash: Mapped[str | None]
    totp_secret_enc: Mapped[bytes | None]
    totp_enabled_at: Mapped[datetime | None]
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    language: Mapped[str] = mapped_column(server_default=text("'en'"))
    theme: Mapped[str] = mapped_column(server_default=text("'system'"))
    advanced_mode: Mapped[bool] = mapped_column(server_default=text("false"))
    failed_logins: Mapped[int] = mapped_column(server_default=text("0"))
    locked_until: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    disabled_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    admin_id: Mapped[UUID] = mapped_column(ForeignKey("app.admins.id"))
    token_hash: Mapped[bytes]
    csrf_hash: Mapped[bytes]
    ip: Mapped[Address | None]
    user_agent: Mapped[str | None]
    reauthenticated_at: Mapped[datetime | None]
    last_seen_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class RecoveryCode(Base):
    __tablename__ = "admin_recovery_codes"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    admin_id: Mapped[UUID] = mapped_column(ForeignKey("app.admins.id"))
    code_hash: Mapped[str]
    used_at: Mapped[datetime | None]


class AuditEntry(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(server_default=_NOW)
    tenant_id: Mapped[UUID | None]
    actor_type: Mapped[str]
    actor_id: Mapped[UUID | None]
    actor_label: Mapped[str]
    action: Mapped[str]
    object_type: Mapped[str]
    object_id: Mapped[str | None]
    object_label: Mapped[str | None]
    changes: Mapped[Json | None]
    ip: Mapped[Address | None]


class Setting(Base):
    __tablename__ = "settings"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None]
    key: Mapped[str]
    value: Mapped[Json]
    updated_by: Mapped[UUID | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class Secret(Base):
    __tablename__ = "secrets"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None]
    name: Mapped[str]
    value_enc: Mapped[bytes]
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class ConfigVersion(Base):
    __tablename__ = "config_versions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    reason: Mapped[str]
    checksum: Mapped[bytes]
    archive_enc: Mapped[bytes]
    status: Mapped[str]
    test_output: Mapped[str | None]
    created_by: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    activated_at: Mapped[datetime | None]


class Node(Base):
    __tablename__ = "nodes"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    name: Mapped[str]
    role: Mapped[str]
    address: Mapped[Address]
    app_version: Mapped[str | None]
    freeradius_version: Mapped[str | None]
    last_seen_at: Mapped[datetime | None]


class HealthCheck(Base):
    __tablename__ = "health_checks"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    node_id: Mapped[UUID] = mapped_column(ForeignKey("app.nodes.id"))
    check_key: Mapped[str]
    subject: Mapped[str] = mapped_column(server_default=text("''"))
    status: Mapped[str]
    detail: Mapped[Json | None]
    checked_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class MessageProvider(Base):
    __tablename__ = "message_providers"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None]
    channel: Mapped[str]
    provider_key: Mapped[str]
    config: Mapped[Json]
    credentials_enc: Mapped[bytes | None]
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    last_test_at: Mapped[datetime | None]
    last_test_ok: Mapped[bool | None]


class OneTimeToken(Base):
    __tablename__ = "one_time_tokens"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None]
    purpose: Mapped[str]
    admin_id: Mapped[UUID | None]
    token_hash: Mapped[bytes]
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None]
    event: Mapped[str]
    channel: Mapped[str]
    recipient: Mapped[str]
    dedupe_key: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default=text("'queued'"))
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    sent_at: Mapped[datetime | None]
