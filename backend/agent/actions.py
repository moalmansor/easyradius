"""The only things the helper can do. Every input is checked here, whoever sent it."""

import fcntl
import ipaddress
import os
import re
import shutil
import socket
import ssl
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import probe
from .services import Control, run

KEEP_VERSIONS = 20
MANAGED = "# managed by EasyRADIUS - do not edit; changes are lost"
_FILE = re.compile(r"^(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*){0,3}$")
_NAME = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+$")


_ID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
_SECRET = re.compile(r"^[A-Za-z0-9_.@+=-]{8,128}\Z")
# "older" is read by sites-enabled/main. The other kind of protection, limit_proxy_state, always stays on.
_DEVICE_FILE = """{managed}
client "{name}" {{
	{kind} = {address}
	secret = "{secret}"
	shortname = "{name}"
	require_message_authenticator = no
	limit_proxy_state = yes
	older = {older}
}}
"""


_ATTRIBUTE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,80}\Z")
_ANSWER = re.compile(r"^Received (Disconnect|CoA)-(ACK|NAK) ", re.MULTILINE)
_CAUSE = re.compile(r"^\s*Error-Cause = (\S+)\s*$", re.MULTILINE)


class Refused(Exception):
    """The request is not acceptable. The message is technical, not a secret."""


class Actions:
    def __init__(self, state: Path, control: Control, *, group: str, web_group: str, proxy: str, api: str):
        self.state = state
        self.radius = state / "radius"
        self.web = state / "web"
        self.control = control
        self.group = group
        self.web_group = web_group
        self.proxy = proxy
        self.api = api
        self.table: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "config_apply": self.config_apply,
            "config_test": self.config_test,
            "device_command": self.device_command,
            "devices_sync": self.devices_sync,
            "device_problems": self.device_problems,
            "service_status": self.service_status,
            "web_certificate": self.web_certificate,
        }

    def handle(self, action: str, data: dict[str, Any]) -> dict[str, Any]:
        if action not in self.table:
            raise Refused("unknown action")
        return self.table[action](data)

    # ------------------------------------------------------------ helpers
    @contextmanager
    def _alone(self) -> Iterator[None]:
        """One change at a time."""
        with (self.state / ".agent.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _write(self, path: Path, content: str, group: str) -> None:
        """Written next to the target and then renamed, so nobody ever reads half a file."""
        temporary = path.with_name(f".{path.name}.new")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(content)
            os.fchmod(file.fileno(), 0o640)
            file.flush()
            os.fsync(file.fileno())
        shutil.chown(temporary, group=group)
        temporary.replace(path)

    def _point(self, link: Path, target: str) -> None:
        temporary = link.with_name(f".{link.name}.new")
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(target)
        temporary.replace(link)

    @staticmethod
    def _version(data: dict[str, Any]) -> str:
        version = data.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or not 0 < version < 10**12:
            raise Refused("version must be a positive number")
        return str(version)

    # ------------------------------------------------------------ FreeRADIUS configuration
    def _make_folder(self, folder: Path) -> None:
        folder.mkdir(mode=0o750, exist_ok=True)
        folder.chmod(0o750)
        shutil.chown(folder, group=self.group)

    def _build(self, folder: Path, files: Any) -> None:
        if not isinstance(files, dict) or not 0 < len(files) <= 2000:
            raise Refused("files must be a list of names and contents")
        for name, content in files.items():
            if not isinstance(name, str) or not _FILE.match(name) or not isinstance(content, str):
                raise Refused("a file name or its content is not allowed")
            if not content.startswith(MANAGED) or len(content) > 2_000_000:
                raise Refused(f"{name} is not a file made by EasyRADIUS")
        shutil.rmtree(folder, ignore_errors=True)
        self._make_folder(folder)
        for name, content in files.items():
            path = folder / name
            for parent in reversed(path.relative_to(folder).parents[:-1]):
                self._make_folder(folder / parent)
            self._write(path, content, self.group)

    @staticmethod
    def _healthy(check: Any) -> bool:
        """Alive, and a real login with a password works, within 10 seconds."""
        target = probe.Target(str(check["host"]), str(check["secret"]))
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if probe.alive(target, timeout=1.0):
                answer = probe.login(target, str(check["username"]), str(check["password"]), timeout=3.0)
                if answer == probe.ACCESS_ACCEPT:
                    return True
            time.sleep(0.3)
        return False

    def _active(self) -> str | None:
        link = self.radius / "active"
        return str(link.readlink()) if link.is_symlink() else None

    def _switch(self, version: str, check: Any) -> bool:
        self._point(self.radius / "active", version)
        return self.control.restart_radius() and self._healthy(check)

    def _device_folders(self) -> dict[int, Path]:
        folders = {4: self.radius / "clients.d" / "ipv4", 6: self.radius / "clients.d" / "ipv6"}
        self._make_folder(self.radius)
        self._make_folder(self.radius / "clients.d")
        for folder in folders.values():
            self._make_folder(folder)
        return folders

    def devices_sync(self, data: dict[str, Any]) -> dict[str, Any]:
        """The complete list of routers: one file per address. FreeRADIUS notices changes by itself."""
        devices = data.get("devices")
        if not isinstance(devices, list) or len(devices) > 20_000:
            raise Refused("devices must be a list")
        wanted: dict[tuple[int, str], str] = {}
        for device in devices:
            if not isinstance(device, dict) or set(device) != {"id", "address", "secret", "older"}:
                raise Refused("a device needs id, address, secret and older")
            name, address, secret = str(device["id"]), _address(device["address"]), str(device["secret"])
            if not _ID.match(name) or not _SECRET.match(secret) or not isinstance(device["older"], bool):
                raise Refused("a device has a value that is not allowed")
            wanted[address.version, str(address)] = _DEVICE_FILE.format(
                managed=MANAGED,
                name=name,
                kind="ipaddr" if address.version == 4 else "ipv6addr",
                address=address,
                secret=secret,
                older="yes" if device["older"] else "no",
            )
        with self._alone():
            changed = 0
            for version, folder in self._device_folders().items():
                for path in folder.iterdir():
                    if (version, path.name) not in wanted:
                        path.unlink()
                        changed += 1
            folders = self._device_folders()
            for (version, name), content in wanted.items():
                path = folders[version] / name
                if not path.exists() or path.read_text(encoding="utf-8") != content:
                    self._write(path, content, self.group)
                    changed += 1
        return {"result": "ok", "changed": changed}

    def device_problems(self, _data: dict[str, Any]) -> dict[str, Any]:
        """Routers that lately used a wrong shared password, from the log of FreeRADIUS."""
        return {"result": "ok", "password_wrong": self.control.wrong_passwords()}

    @staticmethod
    def _test(folder: Path) -> tuple[bool, str]:
        test = run("freeradius", "-XC", "-l", "stdout", "-d", str(folder))
        return test.returncode == 0, "\n".join((test.stdout + test.stderr).splitlines()[-25:])

    def config_test(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._alone():
            self._device_folders()
            folder = self.radius / "test"
            try:
                self._build(folder, data.get("files"))
                good, output = self._test(folder)
            finally:
                shutil.rmtree(folder, ignore_errors=True)
            return {"result": "active" if good else "rejected", "output": output}

    def config_apply(self, data: dict[str, Any]) -> dict[str, Any]:
        version, check = self._version(data), data.get("check")
        if not isinstance(check, dict) or set(check) != {"host", "secret", "username", "password"}:
            raise Refused("check is missing")
        with self._alone():
            self._device_folders()
            before = self._active()
            if version == before:
                raise Refused("this version is already active")
            folder = self.radius / version
            self._build(folder, data.get("files"))
            good, output = self._test(folder)
            if not good:
                shutil.rmtree(folder, ignore_errors=True)
                return {"result": "rejected", "output": output}
            if self._switch(version, check):
                self._clean_up()
                return {"result": "active", "output": output}
            if before is None:
                (self.radius / "active").unlink()
                return {"result": "failed", "output": output}
            self._point(self.radius / "active", before)
            self.control.restart_radius()
            shutil.rmtree(folder, ignore_errors=True)
            return {"result": "rolled_back", "output": output}

    def _clean_up(self) -> None:
        active = self._active()
        versions = sorted((int(p.name) for p in self.radius.iterdir() if p.name.isdigit()), reverse=True)
        for old in versions[KEEP_VERSIONS:]:
            if str(old) != active:
                shutil.rmtree(self.radius / str(old), ignore_errors=True)

    # ------------------------------------------------------------ services
    # ------------------------------------------------------------ disconnect, and change speed now
    def device_command(self, data: dict[str, Any]) -> dict[str, Any]:
        """Sends one RFC 5176 request to a router and tells what it said. `radclient` knows the words of all brands."""
        address, port, secret = _address(data.get("address")), data.get("port"), data.get("secret")
        kind, attributes = data.get("kind"), data.get("attributes")
        if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
            raise Refused("port must be a number")
        if not isinstance(secret, str) or not _SECRET.match(secret) or kind not in ("disconnect", "coa"):
            raise Refused("the secret or the kind is not allowed")
        if not isinstance(attributes, list) or not 0 < len(attributes) <= 40:
            raise Refused("attributes must be a list")
        lines = []
        for item in attributes:
            if not isinstance(item, list) or len(item) != 2 or not all(isinstance(v, str) for v in item):
                raise Refused("an attribute is not a name and a value")
            name, value = item
            if not _ATTRIBUTE.match(name) or len(value.encode()) > 250 or not value.isprintable():
                raise Refused("an attribute is not allowed")
            lines.append(f"{name} = '" + value.replace("\\", "\\\\").replace("'", "\\'") + "'")
        target = f"[{address}]:{port}" if address.version == 6 else f"{address}:{port}"
        # The secret goes straight into the program: every other program could see it on the command line, and it is
        # never on the disk. The request is in a file that only this helper can read.
        with tempfile.TemporaryDirectory(dir=self.state, prefix=".command-") as folder:
            (Path(folder) / "request").write_text("\n".join(lines) + "\n", encoding="utf-8")
            command = ("radclient", "-x", "-r", "3", "-t", "2", "-S", "/dev/stdin", "-f", f"{folder}/request")
            output = run(*command, target, kind, given=f"{secret}\n").stdout
        answer = _ANSWER.search(output)
        if answer is None:
            sent = re.search(r"^Sent (Disconnect|CoA)-Request ", output, re.MULTILINE)
            return {"result": "no_answer" if sent else "failed", "cause": None if sent else output[-300:]}
        cause = _CAUSE.search(output)
        return {"result": "done" if answer[2] == "ACK" else "refused", "cause": cause[1] if cause else None}

    def service_status(self, _data: dict[str, Any]) -> dict[str, Any]:
        first = run("freeradius", "-v").stdout.split("\n", 1)[0]
        found = re.search(r"Version (\d+\.\d+\.\d+)", first)
        return {
            "result": "ok",
            "services": self.control.status(),
            "freeradius": found.group(1) if found else None,
            "active_config": self._active(),
        }

    # ------------------------------------------------------------ certificate of the web page
    def _served(self, name: str | None, *, trusted: bool) -> str | None:
        """The certificate the web server really shows: its fingerprint, or None."""
        host, _, port = self.proxy.rpartition(":")
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if not trusted:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        try:
            with (
                socket.create_connection((host, int(port)), timeout=5) as plain,
                context.wrap_socket(plain, server_hostname=name or "localhost") as secure,
            ):
                shown = secure.getpeercert(binary_form=True)
        except OSError:
            return None
        return ssl.DER_cert_to_PEM_cert(shown).strip() if shown else None

    def _caddyfile(self, mode: str, name: str | None, email: str | None, files: str) -> str:
        tls = f"tls {self.web}/{files}/cert.pem {self.web}/{files}/key.pem"
        sites = f":443 {{\n\t{tls}\n\timport easyradius\n}}\n"
        docker = os.environ.get("ER_AGENT_MODE") == "docker"
        options = "\tadmin off\n" if docker else "\tadmin unix//run/caddy/admin.sock\n"
        if mode == "lets_encrypt" and name:
            options += f"\temail {email}\n" if email else ""
            issuer = "tls {\n\t\tissuer acme {\n\t\t\tprofile shortlived\n\t\t}\n\t}\n\t" if _is_ip(name) else ""
            # Browsers remember to use HTTPS only (HSTS), but only with a certificate that they trust.
            hsts = 'header Strict-Transport-Security "max-age=31536000"\n\t'
            sites = f"{name} {{\n\t{issuer}{hsts}import easyradius\n}}\n{sites}"
        template = (Path(__file__).parent / "Caddyfile.template").read_text(encoding="utf-8")
        for key, value in {"@OPTIONS@": options, "@SITES@": sites, "@API@": self.api}.items():
            template = template.replace(key, value)
        return f"{MANAGED}\n{template}"

    def web_certificate(self, data: dict[str, Any]) -> dict[str, Any]:
        mode, name, email = data.get("mode"), data.get("name"), data.get("email")
        certificate, key = data.get("certificate"), data.get("key")
        if mode not in {"self_signed", "upload", "lets_encrypt"}:
            raise Refused("unknown mode")
        if name is not None and not (isinstance(name, str) and (_NAME.match(name) or _is_ip(name))):
            raise Refused("this is not a server name")
        if email is not None and not (isinstance(email, str) and _EMAIL.match(email)):
            raise Refused("this is not an email address")
        with self._alone():
            self.web.mkdir(mode=0o750, exist_ok=True)
            shutil.chown(self.web, group=self.web_group)
            current = self.web / "Caddyfile"
            before = current.read_text(encoding="utf-8") if current.exists() else None
            if mode == "lets_encrypt":
                if not name:
                    raise Refused("a server name is needed")
                # The certificate used until now stays, for people who open the plain address.
                folders = sorted((p for p in self.web.iterdir() if p.name.isdigit()), key=lambda p: int(p.name))
                files = folders[-1].name
            else:
                files = str(time.time_ns())
                self._store_certificate(self.web / files, certificate, key)
            self._write(current, self._caddyfile(mode, name, email, files), self.web_group)
            if shutil.which("caddy"):
                test = run("caddy", "validate", "--adapter", "caddyfile", "--config", str(current))
                if test.returncode != 0:
                    return self._undo_web(before, files, mode, test.stderr[-1500:])
            if not self.control.reload_proxy():
                return self._undo_web(before, files, mode, "the web server did not accept the change")
            if before is None:
                return {"result": "active"}
            deadline = time.monotonic() + (90 if mode == "lets_encrypt" else 15)
            while time.monotonic() < deadline:
                if mode == "lets_encrypt":
                    if self._served(name, trusted=True):
                        return {"result": "active"}
                elif self._served(None, trusted=False) == _first_certificate(certificate):
                    return {"result": "active"}
                time.sleep(0.5)
            return self._undo_web(before, files, mode, "the web server did not show the new certificate")

    def _store_certificate(self, folder: Path, certificate: Any, key: Any) -> None:
        if not isinstance(certificate, str) or not isinstance(key, str) or len(certificate + key) > 200_000:
            raise Refused("certificate and key are needed")
        folder.mkdir(mode=0o750)
        shutil.chown(folder, group=self.web_group)
        self._write(folder / "cert.pem", certificate, self.web_group)
        self._write(folder / "key.pem", key, self.web_group)
        try:
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(folder / "cert.pem", folder / "key.pem")
        except (ssl.SSLError, ValueError) as error:
            shutil.rmtree(folder)
            raise Refused("the certificate and the key do not belong together") from error

    def _undo_web(self, before: str | None, files: str, mode: str, output: str) -> dict[str, Any]:
        if before is not None:
            self._write(self.web / "Caddyfile", before, self.web_group)
            self.control.reload_proxy()
        if mode != "lets_encrypt":
            shutil.rmtree(self.web / files, ignore_errors=True)
        return {"result": "rolled_back" if before is not None else "failed", "output": output}


def _address(value: Any) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    try:
        return ipaddress.ip_address(str(value))
    except ValueError:
        raise Refused("this is not an address") from None


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _first_certificate(chain: Any) -> str:
    end = "-----END CERTIFICATE-----"
    text = str(chain)
    first = text[text.index("-----BEGIN CERTIFICATE-----") : text.index(end) + len(end)]
    return ssl.DER_cert_to_PEM_cert(ssl.PEM_cert_to_DER_cert(first)).strip()
