"""FreeRADIUS 3.2: builds its configuration and talks to it."""

import base64
import hashlib
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from jinja2 import Environment, PackageLoader, StrictUndefined

from agent import probe
from agent.actions import MANAGED

from ...core import helper
from ...core.config import config
from ...core.errors import AppError
from ..interface import (
    Applied,
    ApplyResult,
    Commanded,
    CommandResult,
    LoginResult,
    ServerOptions,
    ServerStatus,
    SystemLogin,
    TryResult,
)
from . import client

_REPLY_MESSAGE, _SESSION_TIMEOUT = 18, 27

FILES = (
    "radiusd.conf",
    "dictionary",
    "clients.conf",
    "mods-enabled/allowance",
    "mods-enabled/always",
    "mods-enabled/chap",
    "mods-enabled/detail",
    "mods-enabled/dynamic_clients",
    "mods-enabled/expr",
    "mods-enabled/mschap",
    "mods-enabled/pap",
    "mods-enabled/sql",
    "policy.d/reports",
    "policy.d/silence",
    "sites-enabled/devices",
    "sites-enabled/main",
    "sites-enabled/waiting",
)
ITERATIONS = 100_000
_PLAIN = re.compile(r"^[A-Za-z0-9_.:/@+=-]+\Z")


def quoted(value: str) -> str:
    """A value in double quotes. Characters with a meaning of their own in FreeRADIUS files are refused:
    every value written here is made by the system and never needs them."""
    if not _PLAIN.match(value):
        raise ValueError("this value cannot be written to a FreeRADIUS file")
    return f'"{value}"'


def _templates() -> Environment:
    found = Environment(
        loader=PackageLoader("easyradius.radius.fr3"),
        undefined=StrictUndefined,
        # Not for a browser: these are configuration files, and `q` quotes every value.
        autoescape=False,  # noqa: S701 # nosemgrep
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    found.filters["q"] = quoted
    return found


class FreeRadius3:
    def build_config(self, options: ServerOptions) -> dict[str, str]:
        database = urlsplit(options.database_url)
        values = {
            "database": {
                "host": database.hostname or "127.0.0.1",
                "port": database.port or 5432,
                "name": database.path.lstrip("/"),
                "user": unquote(database.username or ""),
                "password": unquote(database.password or ""),
            },
            "system": options.system,
            "self_network": options.self_network,
            "ipv6": options.ipv6,
            "devices_dir": str(config().state_dir / "radius/clients.d"),
            "login_key": options.login_key,
        }
        templates = _templates()
        return {n: f"{MANAGED}\n{templates.get_template(f'{n}.j2').render(values)}" for n in FILES}

    @staticmethod
    def _check(system: SystemLogin) -> dict[str, str]:
        return {
            "host": config().radius_host,
            "secret": system.secret,
            "username": system.username,
            "password": system.password,
        }

    @staticmethod
    def _applied(answer: dict[str, str]) -> Applied:
        try:
            return Applied(ApplyResult(answer.get("result", "")), answer.get("output", ""))
        except ValueError:
            raise AppError("helper_unavailable", technical=answer.get("output")) from None

    def test_config(self, files: dict[str, str]) -> Applied:
        return self._applied(helper.ask("config_test", files=files))

    def apply(self, version: int, files: dict[str, str], system: SystemLogin) -> Applied:
        return self._applied(helper.ask("config_apply", version=version, files=files, check=self._check(system)))

    def send_command(
        self, kind: str, address: str, port: int, secret: str, attributes: list[tuple[str, str]]
    ) -> Commanded:
        """`kind`: disconnect, or coa for a change. Waits at most about 8 seconds for the router."""
        data = {"kind": kind, "address": address, "port": port, "secret": secret, "attributes": attributes}
        answer = helper.ask("device_command", timeout=20, **data)
        try:
            return Commanded(CommandResult(answer.get("result", "")), answer.get("cause"))
        except ValueError:
            return Commanded(CommandResult.FAILED, answer.get("output"))

    def test_login(self, username: str, password: str, secret: str) -> LoginResult:
        try:
            answer = probe.login(probe.Target(config().radius_host, secret), username, password, timeout=5.0)
        except OSError:
            return LoginResult.NO_ANSWER
        known = {probe.ACCESS_ACCEPT: LoginResult.ACCEPTED, probe.ACCESS_REJECT: LoginResult.REFUSED}
        return known.get(answer or 0, LoginResult.NO_ANSWER)

    def try_login(self, secret: str, subject: str, username: str, password: str, method: str) -> TryResult | None:
        """Signs in as a router would. `subject` says for which organization and router. None: no answer."""
        name = ((probe.NAS_IDENTIFIER, subject.encode()),)
        target = probe.Target(config().radius_host, secret)
        try:
            answer = client.sign_in(target, username, password, method, name)
        except OSError:
            return None
        if answer is None:
            return None
        seconds = next((int.from_bytes(v) for k, v in answer.attributes if k == _SESSION_TIMEOUT), None)
        accepted = answer.code == probe.ACCESS_ACCEPT
        return TryResult(accepted, answer.text(_REPLY_MESSAGE) or ("ok" if accepted else "unknown_error"), seconds)

    def status(self, system: SystemLogin) -> ServerStatus:
        try:
            answering = probe.alive(probe.Target(config().radius_host, system.secret), tries=2)
        except OSError:
            answering = False
        try:
            found = helper.ask("service_status", timeout=10)
        except AppError:
            found = {}
        return ServerStatus(answering, found.get("freeradius"), found.get("active_config"), found.get("services") or {})

    def password_hash(self, password: str) -> str:
        """The form that rlm_pap reads: digest, number of rounds, salt, hash."""
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
        parts = (ITERATIONS.to_bytes(4, "big"), salt, digest)
        return "HMACSHA2+256:" + ":".join(base64.b64encode(p).decode() for p in parts)


def machine_has_ipv6() -> bool:
    """FreeRADIUS refuses to start when told to listen on IPv6 on a machine without it."""
    forced = os.environ.get("ER_IPV6")
    if forced in {"0", "1"}:
        return forced == "1"
    addresses = Path("/proc/net/if_inet6")
    return addresses.exists() and bool(addresses.read_text().strip())
