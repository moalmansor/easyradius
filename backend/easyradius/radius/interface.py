"""The only door between EasyRADIUS and the RADIUS server.

Nothing outside `easyradius.radius` may know FreeRADIUS words or files, so a future
FreeRADIUS 4 needs a new package next to `fr3` and nothing else.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class LoginResult(StrEnum):
    ACCEPTED = "accepted"
    REFUSED = "refused"
    NO_ANSWER = "no_answer"


class ApplyResult(StrEnum):
    ACTIVE = "active"  # tested, started and healthy
    REJECTED = "rejected"  # the test failed; nothing was changed
    ROLLED_BACK = "rolled_back"  # it started badly; the previous version is active again
    FAILED = "failed"  # first configuration of a new server that did not start


@dataclass(frozen=True)
class SystemLogin:
    """The account the server uses to test itself."""

    username: str
    password: str
    secret: str


@dataclass(frozen=True)
class ServerOptions:
    """Everything that a configuration is built from."""

    database_url: str
    system: SystemLogin
    self_network: str = "127.0.0.1/32"  # where our own test logins come from
    ipv6: bool = False
    login_key: str = ""  # opens the stored login secrets; hexadecimal


@dataclass(frozen=True)
class Applied:
    result: ApplyResult
    output: str = ""


@dataclass(frozen=True)
class ServerStatus:
    answering: bool
    version: str | None
    active_config: str | None
    services: dict[str, str]


@dataclass(frozen=True)
class TryResult:
    """`reason`: one of our reason codes. `seconds`: when the router would end the connection."""

    accepted: bool
    reason: str
    seconds: int | None


class CommandResult(StrEnum):
    DONE = "done"
    REFUSED = "refused"  # the router said no
    NO_ANSWER = "no_answer"
    FAILED = "failed"  # not sent at all


@dataclass(frozen=True)
class Commanded:
    result: CommandResult
    cause: str | None = None


class RadiusServer(Protocol):
    def send_command(
        self, kind: str, address: str, port: int, secret: str, attributes: list[tuple[str, str]]
    ) -> Commanded: ...
    def build_config(self, options: ServerOptions) -> dict[str, str]: ...
    def test_config(self, files: dict[str, str]) -> Applied: ...
    def apply(self, version: int, files: dict[str, str], system: SystemLogin) -> Applied: ...
    def test_login(self, username: str, password: str, secret: str) -> LoginResult: ...
    def try_login(self, secret: str, subject: str, username: str, password: str, method: str) -> TryResult | None: ...
    def status(self, system: SystemLogin) -> ServerStatus: ...
    def password_hash(self, password: str) -> str: ...


def radius_server() -> RadiusServer:
    from .fr3.server import FreeRadius3

    return FreeRadius3()
