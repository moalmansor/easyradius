"""Brands of routers. Everything about a brand is in its folder: how limits are written, and the guides.

A new brand needs a new folder and no change here. An admin's own brands live in /etc/easyradius/brands/."""

import ast
import hashlib
import math
import operator
import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

from ..core.config import config

LANGUAGES = ("en", "ar")
SECTIONS = ("connect", "guest_login", "vpn", "server_down")  # the order on the screen
NEEDED = ("connect", "server_down")
KEY = r"^[a-z][a-z0-9_]{1,39}$"
# These give rights on the router itself, and a user account must never get them (see docs/decisions/0019).
_RIGHTS = re.compile(
    r"^(Mikrotik-Group|Service-Type|Management-Policy-Id|Management-Privilege-Level|Huawei-Exec-Privilege"
    r"|HW-Exec-Privilege|Aruba-Admin-Role|Aruba-Priv-Admin-User|Fortinet-Access-Profile|Ruckus-WSG-User"
    r"|Cisco-Enable.*|.*-Password|.*-Key|Auth-Type|Tmp-.*)$",
    re.IGNORECASE,
)
_SHELL = re.compile(r"shell:|priv-lvl", re.IGNORECASE)


class BrandError(Exception):
    """The files of a brand are not right. The text is for the person who writes them."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Both(_Strict):
    en: str
    ar: str


Support = Literal["yes", "partial", "no", "unverified"]
Feature = Literal["speed_limit", "change_speed_now", "disconnect", "separate_network", "guest_page"]
Kind = Literal["router", "access_point", "controller", "switch"]
Key = Annotated[str, StringConstraints(pattern=KEY)]


class Ability(_Strict):
    support: Support
    note: Both | None = None


class Item(_Strict):
    attribute: Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9-]{1,80}$")]
    value: Annotated[str, StringConstraints(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def no_rights(self) -> Item:
        if _RIGHTS.match(self.attribute) or _SHELL.search(self.value):
            raise ValueError(f"{self.attribute} could give rights on the router itself")
        render(self.value, _EXAMPLE)
        return self


class DataItem(_Strict):
    """How much data is left, so that the router itself stops at the exact byte. Filled in at the sign-in, by SQL."""

    attribute: Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9-]{1,80}$")]
    value: Annotated[str, StringConstraints(pattern=r"^\{data_left( (%|//) [1-9][0-9]{0,17})?\}$")]
    max: Annotated[int, Field(ge=1)] | None = None  # with more left than this, the router can't count it

    @model_validator(mode="after")
    def no_rights(self) -> DataItem:
        if _RIGHTS.match(self.attribute):
            raise ValueError(f"{self.attribute} could give rights on the router itself")
        return self


class Reply(_Strict):
    speed_limit: list[Item] = []
    data_limit: list[DataItem] = []


Identify = Literal["User-Name", "Acct-Session-Id", "Framed-IP-Address", "NAS-IP-Address", "Calling-Station-Id"]


class Command(_Strict):
    """Disconnect and Change speed now: where the router listens, and how it recognizes the connection."""

    port: Annotated[int, Field(ge=1, le=65535)] = 3799
    identify: Annotated[list[Identify], Field(min_length=1)] = ["User-Name", "Acct-Session-Id"]


class RouterLogin(_Strict):
    vpn_looks_like_login: bool = False


class Model(_Strict):
    key: Key
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    features: dict[Feature, Ability] = {}
    reply: Reply | None = None
    router_login: RouterLogin | None = None
    command: Command | None = None


class Evidence(_Strict):
    about: str
    source: Annotated[str, StringConstraints(pattern=r"^https://")]


class Profile(BaseModel):
    reply: Reply
    router_login: RouterLogin
    can_disconnect: bool
    can_change_speed: bool


class Definition(_Strict):
    version: Literal[1] = Field(alias="schema")
    key: Key
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    name_ar: str | None = None
    order: int = 500
    kinds: Annotated[list[Kind], Field(min_length=1)]
    one_password_for_all: bool = False
    features: dict[Feature, Ability]
    reply: Reply
    router_login: RouterLogin = RouterLogin()
    command: Command = Command()
    models: list[Model] = []
    evidence: list[Evidence] = []

    @field_validator("features")
    @classmethod
    def complete(cls, found: dict[str, Ability]) -> dict[str, Ability]:
        if missing := set(Feature.__args__) - set(found):  # type: ignore[attr-defined]
            raise ValueError(f"these features are missing: {', '.join(sorted(missing))}")
        return found

    def model(self, key: str | None) -> Model | None:
        return next((m for m in self.models if m.key == key), None)

    def profile(self, model: str | None) -> str:
        """Routers with the same profile get the same answers."""
        found = self.model(model)
        own = found is not None and (
            found.reply is not None
            or found.router_login is not None
            or bool({"disconnect", "change_speed_now"} & set(found.features))
        )
        return f"{self.key}/{model}" if own else self.key

    def profiles(self) -> dict[str, Profile]:
        found = {self.key: self._profile(None)}
        for model in self.models:
            if (key := self.profile(model.key)) != self.key:
                found[key] = self._profile(model)
        return found

    def _profile(self, model: Model | None) -> Profile:
        can = self.abilities(model.key if model else None)
        return Profile(
            reply=(model and model.reply) or self.reply,
            router_login=(model and model.router_login) or self.router_login,
            can_disconnect=can["disconnect"].support != "no",
            can_change_speed=can["change_speed_now"].support != "no",
        )

    def command_for(self, model: str | None) -> Command:
        found = self.model(model)
        return (found.command if found else None) or self.command

    def abilities(self, model: str | None) -> dict[Feature, Ability]:
        found = self.model(model)
        return {**self.features, **(found.features if found else {})}


# ---------------------------------------------------------------- values
_SIGNS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_EXAMPLE: dict[str, int | str] = {
    "down_kbps": 1, "up_kbps": 1, "down_bps": 1000, "up_bps": 1000, "plan_name": "Example",
}  # fmt: skip


class _Missing(Exception):
    pass


def _work_out(node: ast.AST, values: Mapping[str, Any]) -> Any:
    """Names, whole numbers, + - * // % and min(). Nothing else, so a file can never run a program."""
    match node:
        case ast.Expression(body=body):
            return _work_out(body, values)
        case ast.Constant(value=int() as value) if not isinstance(value, bool):
            return value
        case ast.Name(id=name):
            if name not in _EXAMPLE:
                raise BrandError(f"there is no value with the name {name}")
            if values.get(name) is None:
                raise _Missing
            return values[name]
        case ast.BinOp(left=left, op=op, right=right) if type(op) in _SIGNS:
            return _SIGNS[type(op)](_work_out(left, values), _work_out(right, values))
        case ast.Call(func=ast.Name(id="min"), args=args, keywords=[]) if args:
            return min(_work_out(a, values) for a in args)
    raise BrandError("only names, whole numbers, + - * // % and min() are possible in a value")


def render(template: str, values: Mapping[str, Any]) -> str | None:
    """None when a value is missing: then nothing is sent, which means “unlimited”."""
    parts = re.split(r"\{([^{}]*)\}", template)
    try:
        for i in range(1, len(parts), 2):
            parts[i] = str(_work_out(ast.parse(parts[i].strip(), mode="eval"), values))
    except _Missing:
        return None
    except (SyntaxError, ArithmeticError, TypeError, ValueError) as error:
        raise BrandError(f"this value cannot be worked out: {template}") from error
    return "".join(parts)


def answers(reply: Reply, *, down_kbps: int | None, up_kbps: int | None, plan_name: str) -> list[tuple[str, str]]:
    """The attributes that a router of this brand gets for these limits."""
    # Some brands write both directions into one value. Without a limit in one direction, its number is "very fast".
    if down_kbps is None and up_kbps is not None:
        down_kbps = NO_LIMIT
    if up_kbps is None and down_kbps is not None:
        up_kbps = NO_LIMIT
    values = {
        "down_kbps": down_kbps,
        "up_kbps": up_kbps,
        "down_bps": down_kbps and down_kbps * 1000,
        "up_bps": up_kbps and up_kbps * 1000,
        "plan_name": plan_name,
    }
    return [(i.attribute, value) for i in reply.speed_limit if (value := render(i.value, values)) is not None]


NO_LIMIT = 4_000_000  # 4 Gbps; fits into every brand's number

# ---------------------------------------------------------------- guides
_VALUES = {"server_address", "device_password", "interim_seconds", "interim_minutes"}


def parse_guide(text: str, where: str = "guide") -> dict[str, dict[str, Any]]:
    """A small part of Markdown: `# section`, numbered steps, `- label: value` and code to copy, `> warning`."""
    found: dict[str, dict[str, Any]] = {}
    section: dict[str, Any] | None = None
    code: list[str] | None = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        steps = section["steps"] if section else []
        if code is not None:
            if line == "```":
                steps[-1]["copy"].append({"label": None, "value": "\n".join(code)})
                code = None
            else:
                code.append(raw.removeprefix("   "))
        elif not line:
            continue
        elif raw.startswith("# "):
            name = raw[2:].strip()
            if not re.match(r"^[a-z_]+(@[a-z0-9_]+)?$", name) or name.split("@")[0] not in SECTIONS or name in found:
                raise BrandError(f"{where}, line {number}: “{name}” is not a section, or is there twice")
            section = found[name] = {"intro": [], "steps": [], "warnings": [], "checked": None}
        elif section is None:
            raise BrandError(f"{where}, line {number}: a section like “# connect” must come first")
        elif line.startswith("Checked: "):
            section["checked"] = line.removeprefix("Checked: ")
        elif step := re.match(r"^\d+\. (.+)$", raw):
            steps.append({"text": step[1], "copy": []})
        elif value := re.match(r"^ {3}- (.+?): `(.+)`$", raw):
            if not steps:
                raise BrandError(f"{where}, line {number}: a value needs a step before it")
            steps[-1]["copy"].append({"label": value[1], "value": value[2]})
        elif line == "```" and steps:
            code = []
        elif raw.startswith("> "):
            section["warnings"].append(raw[2:])
        elif not steps:
            section["intro"].append(line)
        else:
            raise BrandError(f"{where}, line {number}: this line is not understood")
    if code is not None:
        raise BrandError(f"{where}: a block of code has no end")
    for name in re.findall(r"\{([a-z_]+)\}", text):
        if name not in _VALUES:
            raise BrandError(f"{where}: there is no value with the name {name}")
    return found


def guide(parsed: Mapping[str, Any], model: str | None, values: Mapping[str, object]) -> list[dict[str, Any]]:
    """The sections for one router, with its own address and password filled in."""

    def fill(text: str) -> str:
        return re.sub(r"\{([a-z_]+)\}", lambda m: str(values.get(m[1], m[0])), text)

    shown = []
    for name in SECTIONS:
        section = parsed.get(f"{name}@{model}") or parsed.get(name)
        if section:
            steps = [
                {"text": fill(s["text"]), "copy": [{"label": c["label"], "value": fill(c["value"])} for c in s["copy"]]}
                for s in section["steps"]
            ]
            shown.append({**section, "key": name, "steps": steps})
    return shown


def minutes(seconds: int) -> int:
    return max(1, math.ceil(seconds / 60))


# ---------------------------------------------------------------- files
class Brand(BaseModel):
    definition: Definition
    guides: dict[str, dict[str, Any]]
    logo: str
    source: Literal["builtin", "custom"]
    checksum: str


def _logo(text: str, where: str) -> str:
    """Shown with <img>, where programs inside a picture never run. Still, a logo has no use for them."""
    if (
        len(text) > 50_000
        or "<svg" not in text
        or re.search(r"<script|<foreignObject|\son\w+\s*=", text, re.IGNORECASE)
    ):
        raise BrandError(f"{where}: this is not a plain SVG picture")
    return text


def read(folder: Path, source: Literal["builtin", "custom"] = "builtin") -> Brand:
    try:
        texts = {name: (folder / name).read_text(encoding="utf-8") for name in (
            "brand.yaml", "guide.en.md", "guide.ar.md", "logo.svg",
        )}  # fmt: skip
        found = Definition.model_validate(yaml.safe_load(texts["brand.yaml"]))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as error:
        raise BrandError(f"{folder.name}: {error}") from error
    if found.key != folder.name:
        raise BrandError(f"{folder.name}: the folder must have the name of the key, {found.key}")
    guides = {lang: parse_guide(texts[f"guide.{lang}.md"], f"{folder.name}/guide.{lang}.md") for lang in LANGUAGES}
    if set(guides["en"]) != set(guides["ar"]):
        raise BrandError(f"{folder.name}: both languages need the same sections")
    models = {m.key for m in found.models}
    for name in guides["en"]:
        if "@" in name and name.split("@")[1] not in models:
            raise BrandError(f"{folder.name}: there is no model for the section {name}")
        if len(guides["en"][name]["steps"]) != len(guides["ar"][name]["steps"]):
            raise BrandError(f"{folder.name}: “{name}” has another number of steps in Arabic")
    if missing := set(NEEDED) - set(guides["en"]):
        raise BrandError(f"{folder.name}: these sections are missing: {', '.join(sorted(missing))}")
    checksum = hashlib.sha256("\0".join(texts.values()).encode()).hexdigest()
    return Brand(
        definition=found, guides=guides, logo=_logo(texts["logo.svg"], folder.name), source=source, checksum=checksum
    )


def _folders(place: Path) -> list[Path]:
    return sorted(p for p in place.iterdir() if p.is_dir()) if place.is_dir() else []


def read_all() -> tuple[dict[str, Brand], list[str]]:
    """Our own brands must be right. A mistake in an admin's own brand only leaves out that one."""
    found = {folder.name: read(folder) for folder in _folders(config().brands_dir)}
    problems = []
    for folder in _folders(config().state_dir / "brands"):
        try:
            found[folder.name] = read(folder, "custom")
        except BrandError as error:
            problems.append(str(error))
    return found, problems


@cache
def json_schema() -> dict[str, Any]:
    return Definition.model_json_schema()
