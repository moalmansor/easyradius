"""The root helper refuses everything it does not know, and always goes back when something fails."""

import grp
import json
import os
import socket
import ssl
import subprocess
import threading
from pathlib import Path

import pytest

from agent import actions as agent_actions
from agent import probe
from agent.actions import MANAGED, Actions, Refused
from agent.server import Server
from easyradius.core.webcert import make_self_signed

GROUP = grp.getgrgid(os.getgid()).gr_name
CHECK = {"host": "127.0.0.1", "secret": "s", "username": "u", "password": "p"}


class FakeControl:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def restart_radius(self) -> bool:
        self.calls.append("restart")
        return True

    def reload_proxy(self) -> bool:
        self.calls.append("reload")
        return True

    def status(self) -> dict[str, str]:
        return {"freeradius": "active"}


@pytest.fixture
def control() -> FakeControl:
    return FakeControl()


@pytest.fixture
def helper(tmp_path, control, monkeypatch) -> Actions:
    found = Actions(tmp_path, control, group=GROUP, web_group=GROUP, proxy="127.0.0.1:1", api="api:8000")
    found.good_config = found.healthy = True  # type: ignore[attr-defined]

    def run(*command: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
        code = 0 if command[0] != "freeradius" or found.good_config else 1  # type: ignore[attr-defined]
        return subprocess.CompletedProcess(command, code, "FreeRADIUS Version 3.2.11, for host", "the reason")

    monkeypatch.setattr(agent_actions, "run", run)
    monkeypatch.setattr(agent_actions.shutil, "which", lambda _name: None)
    monkeypatch.setattr(Actions, "_healthy", staticmethod(lambda _check: found.healthy))  # type: ignore[attr-defined]
    return found


def files(text: str = "x") -> dict[str, str]:
    return {"radiusd.conf": f"{MANAGED}\n{text}\n", "mods-enabled/sql": f"{MANAGED}\n"}


def apply(helper: Actions, version: int, **more: object) -> dict:
    return helper.handle("config_apply", {"version": version, "files": files(str(version)), "check": CHECK, **more})


def test_apply_and_modes(helper, tmp_path):
    assert apply(helper, 1)["result"] == "active"
    written = tmp_path / "radius/active/mods-enabled/sql"
    assert written.read_text().startswith(MANAGED)
    assert written.stat().st_mode & 0o777 == 0o640
    assert (tmp_path / "radius/1/mods-enabled").stat().st_mode & 0o777 == 0o750


def test_a_bad_configuration_changes_nothing(helper, control, tmp_path):
    apply(helper, 1)
    helper.good_config = False
    control.calls.clear()
    answer = apply(helper, 2)
    assert answer["result"] == "rejected"
    assert "the reason" in answer["output"]
    assert control.calls == []  # FreeRADIUS was not even restarted
    assert os.readlink(tmp_path / "radius/active") == "1"
    assert not (tmp_path / "radius/2").exists()


def test_an_unhealthy_start_goes_back(helper, control, tmp_path):
    apply(helper, 1)
    helper.healthy = False
    control.calls.clear()
    assert apply(helper, 2)["result"] == "rolled_back"
    assert control.calls == ["restart", "restart"]
    assert (tmp_path / "radius/active/radiusd.conf").read_text() == f"{MANAGED}\n1\n"


def test_first_configuration_that_fails(helper, tmp_path):
    helper.healthy = False
    assert apply(helper, 1)["result"] == "failed"
    assert not (tmp_path / "radius/active").is_symlink()


def test_only_twenty_versions_stay(helper, tmp_path):
    for number in range(1, 24):
        apply(helper, number)
    assert sorted(int(p.name) for p in (tmp_path / "radius").iterdir() if p.name.isdigit()) == list(range(4, 24))


def test_test_only(helper, control, tmp_path):
    assert helper.handle("config_test", {"files": files()})["result"] == "active"
    helper.good_config = False
    assert helper.handle("config_test", {"files": files()})["result"] == "rejected"
    assert control.calls == []
    assert [p for p in (tmp_path / "radius").rglob("*") if p.is_file()] == []  # only the empty folder for routers


@pytest.mark.parametrize(
    "name", ["../evil", "/etc/passwd", "a/../../b", "a//b", ".hidden", "a b", "a\nb", "a/b/c/d/e", "", "-x"]
)
def test_file_names(helper, name):
    with pytest.raises(Refused):
        helper.handle("config_apply", {"version": 1, "check": CHECK, "files": {name: f"{MANAGED}\n"}})


@pytest.mark.parametrize(
    ("action", "data"),
    [
        ("run", {"command": "id"}),
        ("config_apply", {"version": "1; id", "files": files(), "check": CHECK}),
        ("config_apply", {"version": True, "files": files(), "check": CHECK}),
        ("config_apply", {"version": 1, "files": {"radiusd.conf": "no mark"}, "check": CHECK}),
        ("config_apply", {"version": 1, "files": files()}),
        ("config_apply", {"version": 1, "files": {}, "check": CHECK}),
        ("web_certificate", {"mode": "other"}),
        ("web_certificate", {"mode": "lets_encrypt", "name": "a.example\n}\nevil {"}),
        ("web_certificate", {"mode": "lets_encrypt", "name": "a.example", "email": "x@y.z\n}"}),
        ("web_certificate", {"mode": "upload", "certificate": "x", "key": "y"}),
        ("web_certificate", {"mode": "upload"}),
    ],
)
def test_bad_requests(helper, action, data):
    with pytest.raises(Refused):
        helper.handle(action, data)


# ---------------------------------------------------------------- web certificate
class Tls:
    """A small web server that shows whatever certificate the Caddyfile names, like Caddy does."""

    def __init__(self, web: Path) -> None:
        self.web = web
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.works = True
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                plain, _ = self.listener.accept()
            except OSError:
                return
            try:
                line = next(
                    x for x in (self.web / "Caddyfile").read_text().splitlines() if x.strip().startswith("tls /")
                )
                _, certificate, key = line.split()
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.minimum_version = ssl.TLSVersion.TLSv1_2
                if self.works:
                    context.load_cert_chain(certificate, key)
                with context.wrap_socket(plain, server_side=True) as secure:
                    secure.recv(1)
            except OSError, StopIteration:
                plain.close()


@pytest.fixture
def tls(helper, tmp_path):
    found = Tls(tmp_path / "web")
    helper.proxy = f"127.0.0.1:{found.listener.getsockname()[1]}"
    yield found
    found.listener.close()


def certificate(helper: Actions, **data: object) -> dict:
    pem, key = make_self_signed(["203.0.113.7"])
    return helper.handle("web_certificate", {"mode": "self_signed", "certificate": pem, "key": key, **data})


def test_web_certificate_is_checked_from_outside(helper, tls, tmp_path):
    assert certificate(helper)["result"] == "active"
    first = (tmp_path / "web/Caddyfile").read_text()
    assert certificate(helper)["result"] == "active"
    second = (tmp_path / "web/Caddyfile").read_text()
    assert first != second
    assert "frame-ancestors 'none'" in second


def test_web_certificate_goes_back(helper, tls, tmp_path, monkeypatch):
    certificate(helper)
    before = (tmp_path / "web/Caddyfile").read_text()
    folders = sorted(p.name for p in (tmp_path / "web").iterdir() if p.is_dir())
    monkeypatch.setattr(Actions, "_served", lambda *_a, **_k: None)
    clock = iter(range(0, 10_000, 50))
    monkeypatch.setattr(agent_actions.time, "monotonic", lambda: next(clock))
    assert certificate(helper)["result"] == "rolled_back"
    assert (tmp_path / "web/Caddyfile").read_text() == before
    assert sorted(p.name for p in (tmp_path / "web").iterdir() if p.is_dir()) == folders


def test_lets_encrypt_keeps_the_plain_address_working(helper, tls, tmp_path, monkeypatch):
    certificate(helper)
    monkeypatch.setattr(Actions, "_served", lambda *_a, **_k: "trusted")
    data = {"mode": "lets_encrypt", "name": "wifi.example.com", "email": "a@example.com"}
    assert helper.handle("web_certificate", data)["result"] == "active"
    text = (tmp_path / "web/Caddyfile").read_text()
    assert "wifi.example.com {" in text and ":443 {" in text and "email a@example.com" in text
    assert text.count("Strict-Transport-Security") == 1
    helper.handle("web_certificate", {"mode": "lets_encrypt", "name": "203.0.113.7"})
    assert "profile shortlived" in (tmp_path / "web/Caddyfile").read_text()


# ---------------------------------------------------------------- the socket
def ask(path: Path, line: bytes) -> bytes:
    with socket.socket(socket.AF_UNIX) as one:
        one.connect(str(path))
        one.sendall(line + b"\n")
        return one.makefile("rb").readline()


def test_socket(helper, tmp_path):
    path = tmp_path / "s"
    with Server(path, helper, {os.getuid()}, GROUP) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        assert path.stat().st_mode & 0o777 == 0o660
        good = json.loads(ask(path, b'{"action": "service_status"}'))
        assert good["freeradius"] == "3.2.11"
        for bad in (b"nonsense", b"[]", b"{}", b'{"action": "x"}', b'{"action": "config_apply", "data": 5}'):
            assert json.loads(ask(path, bad))["result"] == "refused"
        server.allowed = {os.getuid() + 1}
        try:
            refused = ask(path, b'{"action": "service_status"}')
        except ConnectionResetError:
            refused = b""
        assert refused == b""
        server.shutdown()


# ---------------------------------------------------------------- RADIUS packets
def test_forged_answers_are_not_accepted():
    """An answer with a wrong signature or without its seal counts as no answer."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))

    def reply() -> None:
        data, sender = server.recvfrom(4096)
        server.sendto(bytes([2, data[1], 0, 20]) + bytes(16), sender)

    threading.Thread(target=reply, daemon=True).start()
    assert probe.ask(probe.Target("127.0.0.1", "s", server.getsockname()[1]), timeout=1) is None
    server.close()


def test_password_hiding_matches_the_standard():
    # Example of RFC 2865, section 7.1
    authenticator = bytes.fromhex("0f403f9473978057bd83d5cb98f4227a")
    hidden = probe._hide(b"arctangent", b"xyzzy5461", authenticator)
    assert hidden.hex() == "0dbe708d93d413ce3196e43f782a0aee"


# ---------------------------------------------------------------- commands to routers
COMMAND = {
    "address": "192.0.2.1", "port": 3799, "secret": "a-shared-password-1", "kind": "disconnect",
    "attributes": [["User-Name", "sara"]],
}  # fmt: skip


@pytest.mark.parametrize(
    "wrong",
    [
        {"address": "router.example.com"}, {"address": None}, {"port": 0}, {"port": "3799"}, {"port": True},
        {"secret": "a\nb"}, {"secret": ""}, {"kind": "auth"}, {"kind": "-f/etc/shadow"}, {"attributes": []},
        {"attributes": [["User-Name"]]}, {"attributes": [["User-Name = x\nFoo", "x"]]},
        {"attributes": [["User-Name", "x\nFilter-Id = 'y'"]]}, {"attributes": [["User-Name", 5]]},
        {"attributes": [["User-Name", "x" * 251]]}, {"attributes": [["User-Name", "x"]] * 41},
    ],
)  # fmt: skip
def test_strange_commands_are_refused(helper, wrong):
    with pytest.raises(Refused):
        helper.device_command(COMMAND | wrong)


def test_command_hides_the_password_and_keeps_quotes(helper, monkeypatch):
    seen = {}

    def run(*command: str, given: str) -> subprocess.CompletedProcess[str]:
        seen["command"], seen["given"] = command, given
        seen["request"] = Path(command[command.index("-f") + 1]).read_text(encoding="utf-8")
        seen["mode"] = Path(command[command.index("-f") + 1]).parent.stat().st_mode & 0o777
        return subprocess.CompletedProcess(command, 0, "Sent Disconnect-Request Id 1", "")

    monkeypatch.setattr(agent_actions, "run", run)
    answer = helper.device_command(COMMAND | {"attributes": [["User-Name", "o'neil\\"]]})
    assert answer == {"result": "no_answer", "cause": None}
    assert COMMAND["secret"] not in " ".join(seen["command"]) + seen["request"]
    assert seen["given"] == COMMAND["secret"] + "\n"
    assert seen["request"] == "User-Name = 'o\\'neil\\\\'\n" and seen["mode"] == 0o700
    assert not list(helper.state.glob(".command-*"))
