"""Tables. The reference is docs/data-model.sql; the migrations create them."""

from datetime import date, datetime, time
from ipaddress import IPv4Address, IPv6Address
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, LargeBinary, MetaData, SmallInteger, Text, text
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, INET, JSONB, MACADDR, TIMESTAMP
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
    logo_file_id: Mapped[UUID | None]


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
    user_id: Mapped[UUID | None]
    event: Mapped[str]
    channel: Mapped[str]
    recipient: Mapped[str]
    dedupe_key: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default=text("'queued'"))
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    sent_at: Mapped[datetime | None]


class Site(Base):
    __tablename__ = "sites"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    name: Mapped[str]
    time_zone: Mapped[str | None]


class SetupStep(Base):
    __tablename__ = "setup_progress"
    tenant_id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    item: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(server_default=text("'open'"))
    draft: Mapped[Json | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    name: Mapped[str]
    description: Mapped[str | None]
    template_key: Mapped[str | None]
    priority: Mapped[int]
    is_default: Mapped[bool] = mapped_column(server_default=text("false"))
    down_kbps: Mapped[int | None]
    up_kbps: Mapped[int | None]
    max_devices: Mapped[int | None]
    data_limit_bytes: Mapped[int | None] = mapped_column(BigInteger)
    data_period: Mapped[str | None]
    time_limit_seconds: Mapped[int | None] = mapped_column(BigInteger)
    time_period: Mapped[str | None]
    reset_day: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    reset_weekday: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    reset_hour: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    on_limit: Mapped[str] = mapped_column(server_default=text("'block'"))
    slow_down_kbps: Mapped[int | None]
    slow_up_kbps: Mapped[int | None]
    valid_for_seconds: Mapped[int | None] = mapped_column(BigInteger)
    valid_from: Mapped[str] = mapped_column(server_default=text("'first_login'"))
    archived_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class PlanHours(Base):
    __tablename__ = "plan_hours"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("app.plans.id"))
    weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    start_time: Mapped[time]
    end_time: Mapped[time]


class Brand(Base):
    __tablename__ = "brands"
    key: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    schema_version: Mapped[int]
    definition: Mapped[Json]
    checksum: Mapped[bytes]
    source: Mapped[str] = mapped_column(server_default=text("'builtin'"))
    sort_order: Mapped[int] = mapped_column(server_default=text("100"))
    loaded_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class BrandProfile(Base):
    __tablename__ = "brand_profiles"
    key: Mapped[str] = mapped_column(primary_key=True)
    brand_key: Mapped[str] = mapped_column(ForeignKey("app.brands.key"))
    vpn_looks_like_login: Mapped[bool]
    can_disconnect: Mapped[bool]
    can_change_speed: Mapped[bool]
    data_limit: Mapped[list[Json]] = mapped_column(JSONB)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    site_id: Mapped[UUID] = mapped_column(ForeignKey("app.sites.id"))
    brand_key: Mapped[str] = mapped_column(ForeignKey("app.brands.key"))
    profile: Mapped[str] = mapped_column(ForeignKey("app.brand_profiles.key"))
    kind: Mapped[str] = mapped_column(server_default=text("'router'"))
    model: Mapped[str | None]
    name: Mapped[str]
    location_note: Mapped[str | None]
    address: Mapped[Address]
    secret_enc: Mapped[bytes]
    allow_older: Mapped[bool] = mapped_column(server_default=text("false"))
    allow_older_confirmed_by: Mapped[UUID | None]
    interim_seconds: Mapped[int] = mapped_column(server_default=text("300"))
    coa_port: Mapped[int | None]
    when_server_down: Mapped[str | None]
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    last_seen_at: Mapped[datetime | None]
    last_problem: Mapped[str | None]
    last_problem_at: Mapped[datetime | None]
    last_accounting_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class UnknownDevice(Base):
    __tablename__ = "unknown_devices"
    address: Mapped[Address] = mapped_column(primary_key=True)
    first_seen_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    last_seen_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    attempts: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    dismissed_at: Mapped[datetime | None]


class RouterStep(Base):
    __tablename__ = "router_steps"
    device_id: Mapped[UUID] = mapped_column(ForeignKey("app.devices.id"), primary_key=True)
    step: Mapped[str] = mapped_column(primary_key=True)
    confirmed_by: Mapped[UUID | None]
    confirmed_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(server_default=text("'person'"))
    username: Mapped[str] = mapped_column(CITEXT)
    full_name: Mapped[str | None]
    email: Mapped[str | None] = mapped_column(CITEXT)
    phone: Mapped[str | None]
    reference_number: Mapped[str | None]
    plan_id: Mapped[UUID | None] = mapped_column(ForeignKey("app.plans.id"))
    status: Mapped[str] = mapped_column(server_default=text("'active'"))
    paused_until: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    first_login_at: Mapped[datetime | None]
    last_login_at: Mapped[datetime | None]
    notes: Mapped[str | None]
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class UserCredential(Base):
    __tablename__ = "user_credentials"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app.users.id"), primary_key=True)
    nt_hash_enc: Mapped[bytes | None]
    pbkdf2_sha256: Mapped[str | None]
    generated_secret_enc: Mapped[bytes | None]
    changed_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class UserOverride(Base):
    __tablename__ = "user_overrides"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app.users.id"), primary_key=True)
    down_kbps: Mapped[int | None]
    up_kbps: Mapped[int | None]
    max_devices: Mapped[int | None]
    data_limit_bytes: Mapped[int | None] = mapped_column(BigInteger)
    time_limit_seconds: Mapped[int | None] = mapped_column(BigInteger)
    unlimited: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class ClientDevice(Base):
    __tablename__ = "client_devices"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app.users.id"))
    mac: Mapped[str] = mapped_column(MACADDR)
    expires_at: Mapped[datetime | None]
    first_seen_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    last_seen_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class VoucherBatch(Base):
    __tablename__ = "voucher_batches"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("app.plans.id"))
    name: Mapped[str]
    quantity: Mapped[int]
    valid_for_seconds: Mapped[int | None] = mapped_column(BigInteger)
    valid_from: Mapped[str] = mapped_column(server_default=text("'first_login'"))
    use_before: Mapped[datetime | None]
    people_per_code: Mapped[int] = mapped_column(server_default=text("1"))
    created_by: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class Voucher(Base):
    __tablename__ = "vouchers"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app.users.id"), primary_key=True)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("app.voucher_batches.id"))
    serial: Mapped[int]
    cancelled_at: Mapped[datetime | None]
    printed_at: Mapped[datetime | None]


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID | None]
    alert_key: Mapped[str]
    subject: Mapped[str] = mapped_column(server_default=text("''"))
    severity: Mapped[str]
    detail: Mapped[Json] = mapped_column(server_default=text("'{}'"))
    opened_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    resolved_at: Mapped[datetime | None]


class BulkOperation(Base):
    __tablename__ = "bulk_operations"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    kind: Mapped[str]
    status: Mapped[str]
    parameters: Mapped[Json] = mapped_column(server_default=text("'{}'"))
    total: Mapped[int] = mapped_column(server_default=text("0"))
    succeeded: Mapped[int] = mapped_column(server_default=text("0"))
    problems: Mapped[list[Json]] = mapped_column(JSONB, server_default=text("'[]'"))
    undo_data: Mapped[Json | None]
    undo_until: Mapped[datetime | None]
    created_by: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    finished_at: Mapped[datetime | None]


class StoredFile(Base):
    __tablename__ = "files"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    purpose: Mapped[str]
    media_type: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[bytes]
    content: Mapped[bytes]


class CalendarException(Base):
    __tablename__ = "calendar_exceptions"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    site_id: Mapped[UUID | None]
    plan_id: Mapped[UUID | None]
    name: Mapped[str]
    first_day: Mapped[date]
    last_day: Mapped[date]
    kind: Mapped[str]
    start_time: Mapped[time | None]
    end_time: Mapped[time | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class AllowanceAdjustment(Base):
    __tablename__ = "allowance_adjustments"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    user_id: Mapped[UUID]
    kind: Mapped[str]
    amount: Mapped[int] = mapped_column(BigInteger)
    period_start: Mapped[datetime]
    created_by: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class DeviceCommand(Base):
    __tablename__ = "device_commands"
    __table_args__ = {"schema": "radius"}  # noqa: RUF012
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    device_id: Mapped[UUID]
    radacctid: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str]
    cause: Mapped[str]
    down_kbps: Mapped[int | None]
    up_kbps: Mapped[int | None]
    requested_by: Mapped[UUID | None]
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    error_cause: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
    finished_at: Mapped[datetime | None]


class MessageTemplate(Base):
    __tablename__ = "message_templates"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    event: Mapped[str]
    channel: Mapped[str]
    language: Mapped[str]
    subject: Mapped[str | None]
    body: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(server_default=_NOW)


class ScheduledReport(Base):
    __tablename__ = "scheduled_reports"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=_UUID)
    tenant_id: Mapped[UUID]
    report_key: Mapped[str]
    filters: Mapped[Json]
    format: Mapped[str]
    frequency: Mapped[str]
    send_on: Mapped[int | None] = mapped_column(SmallInteger)
    send_time: Mapped[time]
    language: Mapped[str]
    recipients: Mapped[list[str]] = mapped_column(ARRAY(Text))
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    next_run_at: Mapped[datetime]
    last_sent_at: Mapped[datetime | None]
    created_by: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=_NOW)
