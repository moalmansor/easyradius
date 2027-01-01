"""Routers, access points and switches, their brands, and the places where they stand."""

from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address, IPv6Address, ip_network
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..core import access, crypto, i18n, system
from ..core.audit import difference, record
from ..core.config import config
from ..core.db import system_session
from ..core.errors import AppError
from ..core.models import Address, Device, RouterStep, Site, UnknownDevice
from ..radius import brands
from .deps import ROUTER_PASSWORDS, Caller, needs
from .schemas import Done, Language, Name, Shape, Text

router = APIRouter()
Viewer = Annotated[Caller, Depends(needs("devices.view"), scope="function")]
Manager = Annotated[Caller, Depends(needs("devices.manage"), scope="function")]
ManagerAgain = Annotated[Caller, Depends(needs("devices.manage", password_again=True), scope="function")]
SeesPasswords = Annotated[
    Caller, Depends(needs("devices.manage", password_again=True, within=ROUTER_PASSWORDS), scope="function")
]
Checker = Annotated[Caller, Depends(needs("tools.use"), scope="function")]
SiteManager = Annotated[Caller, Depends(needs("sites.manage"), scope="function")]
DOWN = Literal["refuse", "known_devices", "everyone"]
ONLINE = timedelta(minutes=15)


def _usable(value: Address) -> Address:
    if isinstance(value, IPv6Address) and value.ipv4_mapped:
        value = value.ipv4_mapped
    own = ip_network(config().self_network)
    if value.is_loopback or value.is_multicast or value.is_unspecified or value in own:
        raise ValueError("not_a_router")
    if isinstance(value, IPv4Address) and value.is_reserved:
        raise ValueError("not_a_router")
    return value


RouterAddress = Annotated[IPv4Address | IPv6Address, AfterValidator(_usable)]


class AbilityInfo(BaseModel):
    support: str
    note: str | None


class ModelInfo(BaseModel):
    key: str
    name: str


class BrandInfo(BaseModel):
    key: str
    name: str
    kinds: list[str]
    models: list[ModelInfo]
    one_password_for_all: bool
    own: bool
    features: dict[str, AbilityInfo]


class SiteInfo(BaseModel):
    id: UUID
    name: str
    devices: int


class SiteNew(Shape):
    name: Name


class DeviceFields(Shape):
    brand: Annotated[str, Field(pattern=brands.KEY)]
    model: Annotated[str, Field(pattern=brands.KEY)] | None = None
    kind: brands.Kind = "router"
    name: Name
    address: RouterAddress
    site_id: UUID | None = None
    location_note: Text | None = None
    interim_seconds: Annotated[int, Field(ge=60, le=3600)] = 300
    coa_port: Annotated[int, Field(ge=1, le=65535)] | None = None


class DeviceNew(DeviceFields):
    """`same_password_as`: for brands whose settings have one password for all their access points."""

    same_password_as: UUID | None = None
    public_address_ok: bool = False


class DeviceChange(Shape):
    brand: Annotated[str, Field(pattern=brands.KEY)] | None = None
    model: Annotated[str, Field(pattern=brands.KEY)] | None = None
    kind: brands.Kind | None = None
    name: Name | None = None
    address: RouterAddress | None = None
    site_id: UUID | None = None
    location_note: Text | None = None
    interim_seconds: Annotated[int, Field(ge=60, le=3600)] | None = None
    coa_port: Annotated[int, Field(ge=1, le=65535)] | None = None
    public_address_ok: bool = False


class AllowOlder(Shape):
    allow: bool
    confirm: bool = False


class DeviceInfo(BaseModel):
    id: UUID
    brand: str
    brand_name: str
    model: str | None
    kind: str
    name: str
    address: str
    public_address: bool
    site_id: UUID
    site: str
    location_note: str | None
    interim_seconds: int
    allow_older: bool
    when_server_down: str | None
    status: Literal["online", "quiet", "never", "password_wrong", "older_method"]
    last_seen_at: datetime | None
    last_problem_at: datetime | None
    vpn_looks_like_login: bool
    coa_port: int | None
    usual_coa_port: int
    features: dict[str, AbilityInfo]


class Value(BaseModel):
    label: str | None
    value: str


class Step(BaseModel):
    text: str
    copy_values: list[Value]


class Section(BaseModel):
    key: str
    intro: list[str]
    steps: list[Step]
    warnings: list[str]
    checked: str | None


class Guide(BaseModel):
    """After `visible_seconds` the page hides the password until the admin types their own again."""

    brand: str
    password: str
    visible_seconds: int
    server_address: str
    sections: list[Section]


class CheckState(BaseModel):
    """`reached`: it talked to us. `signed_in`: and its password is right."""

    now: datetime
    state: Literal["waiting", "password_wrong", "older_method", "good"]
    accounting: bool
    reached_from_elsewhere: str | None


class Unknown(BaseModel):
    address: str
    first_seen_at: datetime
    last_seen_at: datetime
    attempts: int


class ServerDown(BaseModel):
    answer: str | None
    confirmed_at: datetime | None
    section: Section


class ServerDownAnswer(Shape):
    answer: DOWN


# ---------------------------------------------------------------- brands
def _usual(name: str, ability: brands.Ability, language: str) -> str | None:
    """Whatever is not a plain yes is explained, also when the brand file has no words of its own."""
    if ability.support == "yes":
        return None
    key = f"no.{name}" if ability.support == "no" else ability.support
    return i18n.text(language, "abilities", key)


def _abilities(definition: brands.Definition, model: str | None, language: str) -> dict[str, AbilityInfo]:
    return {
        name: AbilityInfo(support=a.support, note=getattr(a.note, language) if a.note else _usual(name, a, language))
        for name, a in definition.abilities(model).items()
    }


def _brand_name(definition: brands.Definition, language: str) -> str:
    return definition.name_ar if language == "ar" and definition.name_ar else definition.name


@router.get("/brands", tags=["Brands"])
def read_brands(who: Viewer) -> list[BrandInfo]:
    return [
        BrandInfo(
            key=b.definition.key,
            name=_brand_name(b.definition, who.language),
            kinds=list(b.definition.kinds),
            models=[ModelInfo(key=m.key, name=m.name) for m in b.definition.models],
            one_password_for_all=b.definition.one_password_for_all,
            own=b.source == "custom",
            features=_abilities(b.definition, None, who.language),
        )
        for b in access.all_brands(who.db)
    ]


def _definition(who: Caller, key: str) -> brands.Brand:
    from ..core.models import Brand

    if who.db.get(Brand, key) is None:
        raise AppError("not_found")
    return access.brand_of(who.db, key)


@router.get("/brands/{key}/logo", tags=["Brands"], response_class=Response)
def logo(key: Annotated[str, Field(pattern=brands.KEY)], who: Viewer) -> Response:
    headers = {"Cache-Control": "private, max-age=3600"}
    return Response(_definition(who, key).logo, media_type="image/svg+xml", headers=headers)


# ---------------------------------------------------------------- sites
@router.get("/sites", tags=["Sites"])
def read_sites(who: Viewer) -> list[SiteInfo]:
    count = select(func.count()).where(Device.site_id == Site.id, Device.deleted_at.is_(None)).scalar_subquery()
    rows = who.db.execute(select(Site, count).order_by(Site.id))
    return [SiteInfo(id=s.id, name=s.name, devices=n) for s, n in rows]


def _site_saved(who: Caller, site: Site) -> SiteInfo:
    try:
        with who.db.begin_nested():
            who.db.flush()
    except IntegrityError as error:
        raise AppError("name_in_use", field="name") from error
    return next(s for s in read_sites(who) if s.id == site.id)


@router.post("/sites", tags=["Sites"], status_code=201)
def add_site(data: SiteNew, who: SiteManager) -> SiteInfo:
    site = Site(tenant_id=who.tenant.id, name=data.name)
    who.db.add(site)
    found = _site_saved(who, site)
    record(who.db, who.actor, who.tenant.id, "site.created", "site", site.id, site.name)
    return found


@router.patch("/sites/{site_id}", tags=["Sites"])
def rename_site(site_id: UUID, data: SiteNew, who: SiteManager) -> SiteInfo:
    site = who.db.get(Site, site_id)
    if site is None:
        raise AppError("not_found")
    before, site.name = site.name, data.name
    found = _site_saved(who, site)
    changes = difference({"name": before}, {"name": data.name})
    record(who.db, who.actor, who.tenant.id, "site.changed", "site", site.id, site.name, changes)
    return found


@router.delete("/sites/{site_id}", tags=["Sites"])
def remove_site(site_id: UUID, who: SiteManager) -> Done:
    site = who.db.get(Site, site_id)
    if site is None:
        raise AppError("not_found")
    last = (who.db.scalar(select(func.count()).select_from(Site)) or 0) < 2
    if last or who.db.scalar(select(Device.id).where(Device.site_id == site_id).limit(1)):
        raise AppError("site_in_use")
    record(who.db, who.actor, who.tenant.id, "site.deleted", "site", site.id, site.name)
    who.db.delete(site)
    return Done()


# ---------------------------------------------------------------- routers
def find(who: Caller, device_id: UUID, *, deleted: bool = False) -> Device:
    device = who.db.get(Device, device_id)
    if device is None or (device.deleted_at is not None) != deleted:
        raise AppError("not_found")
    return device


def _status(d: Device) -> Literal["online", "quiet", "never", "password_wrong", "older_method"]:
    if d.last_problem == "password_wrong":
        return "password_wrong"
    if d.last_problem == "older_method":
        return "older_method"
    if d.last_seen_at is None:
        return "never"
    return "online" if datetime.now(UTC) - d.last_seen_at < ONLINE else "quiet"


def show(who: Caller, d: Device, site: str | None = None) -> DeviceInfo:
    definition = access.brand_of(who.db, d.brand_key).definition
    model = definition.model(d.model)
    special = definition.profiles()[d.profile].router_login.vpn_looks_like_login
    return DeviceInfo(
        id=d.id,
        brand=d.brand_key,
        brand_name=model.name if model else _brand_name(definition, who.language),
        model=d.model,
        kind=d.kind,
        name=d.name,
        address=str(d.address),
        public_address=access.is_public(d.address),
        site_id=d.site_id,
        site=site or who.db.get_one(Site, d.site_id).name,
        location_note=d.location_note,
        interim_seconds=d.interim_seconds,
        allow_older=d.allow_older,
        when_server_down=d.when_server_down,
        status=_status(d),
        last_seen_at=d.last_seen_at,
        last_problem_at=d.last_problem_at,
        vpn_looks_like_login=special,
        coa_port=d.coa_port,
        usual_coa_port=definition.command_for(d.model).port,
        features=_abilities(definition, d.model, who.language),
    )


def _save(who: Caller) -> None:
    try:
        with who.db.begin_nested():
            who.db.flush()
    except IntegrityError as error:
        taken = "devices_address_idx" in str(error.orig)
        raise AppError("address_in_use", field="address") if taken else AppError("name_in_use", field="name") from error


def _use_now(who: Caller) -> None:
    """FreeRADIUS reads the list from files, so the change must be saved first. The worker repeats it if it fails."""
    who.db.commit()
    access.sync_devices()


def _set_brand(who: Caller, device: Device, key: str, model: str | None) -> None:
    definition = _definition(who, key).definition
    if model is not None and definition.model(model) is None:
        raise AppError("not_found", field="model")
    if model is None and definition.models:
        model = definition.models[0].key
    device.brand_key, device.model, device.profile = key, model, definition.profile(model)


def _check_address(address: Address, ok: bool) -> None:
    if access.is_public(address) and not ok:
        raise AppError("public_address", field="address")


@router.get("/devices", tags=["Routers"])
def read(who: Viewer) -> list[DeviceInfo]:
    rows = who.db.execute(
        select(Device, Site.name)
        .join(Site, Site.id == Device.site_id)
        .where(Device.deleted_at.is_(None))
        .order_by(func.lower(Device.name))
    )
    return [show(who, d, site) for d, site in rows]


@router.post("/devices", tags=["Routers"], status_code=201)
def create(data: DeviceNew, who: Manager) -> DeviceInfo:
    """Makes a strong password for the router. The setup instructions show it."""
    _check_address(data.address, data.public_address_ok)
    site = data.site_id or who.db.scalars(select(Site.id).order_by(Site.id).limit(1)).one()
    if who.db.get(Site, site) is None:
        raise AppError("not_found", field="site_id")
    fields = data.model_dump(include={"kind", "name", "address", "location_note", "interim_seconds", "coa_port"})
    device = Device(id=UUID(bytes=crypto.random_id()), tenant_id=who.tenant.id, site_id=site, **fields)
    _set_brand(who, device, data.brand, data.model)
    password = access.new_device_password()
    if data.same_password_as:
        password = access.device_password(find(who, data.same_password_as))
    access.set_device_password(device, password)
    who.db.add(device)
    _save(who)
    who.db.refresh(device)
    _forget(device)
    changes = difference({}, data.model_dump(mode="json", include={"name", "address", "brand", "model"}))
    record(who.db, who.actor, who.tenant.id, "device.created", "device", device.id, device.name, changes)
    _use_now(who)
    return show(who, device)


def _forget(device: Device) -> None:
    """The list of unknown routers belongs to the whole server."""
    with system_session() as db:
        access.forget_unknown(db, device.address)


@router.get("/devices/{device_id}", tags=["Routers"])
def read_one(device_id: UUID, who: Viewer) -> DeviceInfo:
    return show(who, find(who, device_id))


@router.patch("/devices/{device_id}", tags=["Routers"])
def change(device_id: UUID, data: DeviceChange, who: Manager) -> DeviceInfo:
    """With another brand, the answers for this router are right from the next sign-in on."""
    device = find(who, device_id)
    before = show(who, device).model_dump(mode="json")
    given = data.model_dump(exclude_unset=True, exclude={"public_address_ok", "brand", "model"})
    if data.address and data.address != device.address:
        _check_address(data.address, data.public_address_ok)
        device.last_seen_at = device.last_problem = device.last_problem_at = device.last_accounting_at = None
    if data.site_id and who.db.get(Site, data.site_id) is None:
        raise AppError("not_found", field="site_id")
    if data.brand or data.model:
        brand = data.brand or device.brand_key
        if brand != device.brand_key:
            device.when_server_down = None  # another router may behave differently
        _set_brand(who, device, brand, data.model)
    for name, value in given.items():
        if value is not None or name in ("location_note", "coa_port"):
            setattr(device, name, value)
    _save(who)
    after = {k: v for k, v in show(who, device).model_dump(mode="json").items() if k in data.model_fields_set}
    changes = difference(before, after)
    record(who.db, who.actor, who.tenant.id, "device.changed", "device", device.id, device.name, changes)
    _use_now(who)
    return show(who, device)


@router.delete("/devices/{device_id}", tags=["Routers"])
def remove(device_id: UUID, who: Manager) -> Done:
    """The router gets no more answers. It can be brought back for 24 hours."""
    device = find(who, device_id)
    device.deleted_at = datetime.now(UTC)
    record(who.db, who.actor, who.tenant.id, "device.deleted", "device", device.id, device.name)
    _use_now(who)
    return Done()


@router.post("/devices/{device_id}/restore", tags=["Routers"])
def restore(device_id: UUID, who: Manager) -> DeviceInfo:
    device = find(who, device_id, deleted=True)
    device.deleted_at = None
    _save(who)
    record(who.db, who.actor, who.tenant.id, "device.restored", "device", device.id, device.name)
    _use_now(who)
    return show(who, device)


@router.post("/devices/{device_id}/new-password", tags=["Routers"])
def new_password(device_id: UUID, who: ManagerAgain) -> Done:
    """The old one stops working within seconds. The setup instructions show the new one."""
    device = find(who, device_id)
    access.set_device_password(device, access.new_device_password())
    record(who.db, who.actor, who.tenant.id, "device.new_password", "device", device.id, device.name)
    _use_now(who)
    return Done()


@router.post("/devices/{device_id}/allow-older", tags=["Routers"])
def allow_older(device_id: UUID, data: AllowOlder, who: Manager) -> DeviceInfo:
    """Less safe, for one router, and only after a clear yes."""
    device = find(who, device_id)
    if data.allow and not data.confirm:
        raise AppError("confirm_older", field="confirm")
    device.allow_older, device.allow_older_confirmed_by = data.allow, who.admin.id if data.allow else None
    action = "device.older_allowed" if data.allow else "device.older_refused"
    record(who.db, who.actor, who.tenant.id, action, "device", device.id, device.name)
    _use_now(who)
    return show(who, device)


# ---------------------------------------------------------------- instructions and check
def _section(found: dict[str, Any]) -> Section:
    steps = [Step(text=s["text"], copy_values=[Value(**c) for c in s["copy"]]) for s in found["steps"]]
    return Section(
        key=found["key"], intro=found["intro"], steps=steps, warnings=found["warnings"], checked=found["checked"]
    )


def _sections(who: Caller, device: Device, language: str, values: dict[str, object]) -> list[Section]:
    brand = access.brand_of(who.db, device.brand_key)
    return [_section(s) for s in brands.guide(brand.guides[language], device.model, values)]


@router.get("/devices/{device_id}/guide", tags=["Routers"])
def read_guide(device_id: UUID, who: SeesPasswords, language: Annotated[Language | None, Query()] = None) -> Guide:
    """Every step for this brand, with this server's address and the password of this router filled in.

    The admin must have typed their own password in the last 15 minutes of this session. Each view is recorded."""
    device = find(who, device_id)
    typed = who.session.reauthenticated_at or datetime.now(UTC)
    password = access.device_password(device)
    with system_session() as db:
        address = system.server_address(db)
    values = {
        "server_address": address,
        "device_password": password,
        "interim_seconds": device.interim_seconds,
        "interim_minutes": brands.minutes(device.interim_seconds),
    }
    sections = _sections(who, device, language or who.language, values)
    record(who.db, who.actor, who.tenant.id, "device.password_shown", "device", device.id, device.name)
    return Guide(
        brand=show(who, device).brand_name,
        password=password,
        visible_seconds=max(0, int((typed + ROUTER_PASSWORDS - datetime.now(UTC)).total_seconds())),
        server_address=address,
        sections=[s for s in sections if s.key != "server_down"],
    )


@router.get("/devices/{device_id}/check", tags=["Routers"])
def check(device_id: UUID, who: Checker, since: Annotated[datetime, Query()]) -> CheckState:
    """Ask again every two seconds. What the router did since `since` decides."""
    if since.tzinfo is None:
        raise AppError("invalid", field="since")
    who.db.rollback()
    with system_session() as db:
        access.read_device_problems(db)
    device = find(who, device_id)
    who.db.refresh(device)

    def after(at: datetime | None) -> bool:
        return at is not None and at >= since - timedelta(seconds=1)

    state: Literal["waiting", "password_wrong", "older_method", "good"] = "waiting"
    if device.last_problem and after(device.last_problem_at):
        state = "older_method" if device.last_problem == "older_method" else "password_wrong"
    elif after(device.last_seen_at):
        state = "good"
    stranger = None
    if state == "waiting":
        stranger = who.db.scalar(
            select(UnknownDevice.address)
            .where(UnknownDevice.last_seen_at >= since)
            .order_by(UnknownDevice.last_seen_at.desc())
            .limit(1)
        )
    return CheckState(
        now=datetime.now(UTC),
        state=state,
        accounting=device.last_accounting_at is not None,
        reached_from_elsewhere=str(stranger) if stranger else None,
    )


@router.get("/devices/{device_id}/router-steps/server-down", tags=["Routers"])
def read_server_down(device_id: UUID, who: Viewer, language: Annotated[Language | None, Query()] = None) -> ServerDown:
    """What this router does when this server can't be reached, and how to choose it."""
    device = find(who, device_id)
    sections = _sections(who, device, language or who.language, {})
    step = who.db.get(RouterStep, (device.id, "server_down"))
    return ServerDown(
        answer=device.when_server_down,
        confirmed_at=step.confirmed_at if step and device.when_server_down else None,
        section=next(s for s in sections if s.key == "server_down"),
    )


@router.put("/devices/{device_id}/router-steps/server-down", tags=["Routers"])
def answer_server_down(device_id: UUID, data: ServerDownAnswer, who: Manager) -> DeviceInfo:
    device = find(who, device_id)
    changes = difference({"when_server_down": device.when_server_down}, {"when_server_down": data.answer})
    device.when_server_down = data.answer
    step = RouterStep(
        device_id=device.id, step="server_down", confirmed_by=who.admin.id, confirmed_at=datetime.now(UTC)
    )
    who.db.merge(step)
    record(who.db, who.actor, who.tenant.id, "device.changed", "device", device.id, device.name, changes)
    return show(who, device)


# ---------------------------------------------------------------- unknown routers
@router.get("/unknown-devices", tags=["Routers"])
def read_unknown(who: Viewer) -> list[Unknown]:
    """Addresses that asked this server but are not in the list."""
    rows = who.db.scalars(
        select(UnknownDevice)
        .where(UnknownDevice.dismissed_at.is_(None), UnknownDevice.last_seen_at > datetime.now(UTC) - timedelta(days=7))
        .order_by(UnknownDevice.last_seen_at.desc())
        .limit(20)
    )
    return [
        Unknown(address=str(r.address), first_seen_at=r.first_seen_at, last_seen_at=r.last_seen_at, attempts=r.attempts)
        for r in rows
    ]


@router.post("/unknown-devices/{address}/dismiss", tags=["Routers"])
def dismiss(address: IPv4Address | IPv6Address, who: Manager) -> Done:
    row = who.db.get(UnknownDevice, address)
    if row is None:
        raise AppError("not_found")
    row.dismissed_at = datetime.now(UTC)
    return Done()
