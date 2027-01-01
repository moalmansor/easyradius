"""How the helper starts and stops programs: with systemd, or directly inside Docker."""

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Protocol

RADIUS = "freeradius"
RADIUS_USER = "freerad"
SERVICES = ("easyradius-api", "easyradius-worker", "easyradius-agent", RADIUS, "caddy", "postgresql")


def run(*command: str, timeout: int = 60, given: str | None = None) -> subprocess.CompletedProcess[str]:
    """Never a shell, always a fixed program with separate arguments. `given` is what the program reads (stdin)."""
    return subprocess.run(  # noqa: S603
        command, input=given, capture_output=True, text=True, errors="replace", timeout=timeout, check=False
    )


LOG = "/var/log/freeradius/radius.log"
REPORTS = Path("/var/log/freeradius/radacct")
# The line must start like this, so that a user name inside another message cannot pretend to be one.
_WRONG_PASSWORD = re.compile(
    r"^(?P<at>\w{3} \w{3} [ \d]\d \d\d:\d\d:\d\d \d{4}) : \w+: (?:\(\d+\) +)?"
    r"Dropping packet without response because of error: "
    r"Received packet from \S+ with invalid (?:Message-Authenticator|Request Authenticator)!.*"
    r"\(from client (?P<device>[0-9a-f-]{36})\)$"
)


def wrong_passwords(lines: Iterable[str]) -> dict[str, str]:
    """Device -> last time, in UTC, when it used a wrong shared password."""
    found = {}
    for line in lines:
        if match := _WRONG_PASSWORD.match(line.rstrip()):
            at = datetime.strptime(match["at"], "%a %b %d %H:%M:%S %Y").astimezone()
            found[match["device"]] = at.astimezone(UTC).isoformat()
    return found


class Control(Protocol):
    def wrong_passwords(self) -> dict[str, str]: ...
    def restart_radius(self) -> bool: ...
    def reload_proxy(self) -> bool: ...
    def status(self) -> dict[str, str]: ...


class Systemd:
    def restart_radius(self) -> bool:
        run("systemctl", "reset-failed", RADIUS)
        return run("systemctl", "restart", RADIUS).returncode == 0

    def reload_proxy(self) -> bool:
        # A Caddy that still runs with other settings (right after its installation) can only be restarted.
        return any(run("systemctl", how, "caddy").returncode == 0 for how in ("reload-or-restart", "restart"))

    def wrong_passwords(self) -> dict[str, str]:
        """Only the newest part of the log: this is asked every minute."""
        try:
            with open(LOG, "rb") as log:
                log.seek(max(0, log.seek(0, os.SEEK_END) - 1_000_000))
                return wrong_passwords(log.read().decode("utf-8", "replace").splitlines())
        except FileNotFoundError:
            return {}

    def status(self) -> dict[str, str]:
        return {name: run("systemctl", "is-active", name).stdout.strip() or "unknown" for name in SERVICES}


class Container:
    """In Docker the helper is the parent of FreeRADIUS, and Caddy watches its own file."""

    def __init__(self, config_dir: str) -> None:
        self.command = ["freeradius", "-f", "-l", "stdout", "-d", config_dir]
        self._own_reports()
        self.process: subprocess.Popen[bytes] | None = None
        self.lock = threading.Lock()
        self.lines: deque[str] = deque(maxlen=5000)
        threading.Thread(target=self._keep_running, daemon=True).start()

    @staticmethod
    def _own_reports() -> None:
        """A new Docker volume belongs to root, but FreeRADIUS keeps reports there while the database is away."""
        REPORTS.mkdir(parents=True, exist_ok=True)
        for path in (REPORTS, *REPORTS.rglob("*")):
            shutil.chown(path, RADIUS_USER, RADIUS_USER, follow_symlinks=False)
        REPORTS.chmod(0o750)

    def _start(self) -> None:
        self.process = subprocess.Popen(  # noqa: S603
            self.command, user=RADIUS_USER, group=RADIUS_USER, extra_groups=[], stdout=subprocess.PIPE
        )
        threading.Thread(target=self._pass_on, args=(self.process.stdout,), daemon=True).start()

    def _pass_on(self, output: IO[bytes]) -> None:
        """The log goes to Docker as before; the newest lines are also kept here."""
        for raw in output:
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()
            self.lines.append(raw.decode("utf-8", "replace"))

    def wrong_passwords(self) -> dict[str, str]:
        return wrong_passwords(list(self.lines))

    def _keep_running(self) -> None:
        while True:
            time.sleep(5)
            with self.lock:
                if self.process is not None and self.process.poll() is not None:
                    self._start()

    def restart_radius(self) -> bool:
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                os.kill(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self._start()
        return True

    def reload_proxy(self) -> bool:
        return True

    def status(self) -> dict[str, str]:
        alive = self.process is not None and self.process.poll() is None
        return {RADIUS: "active" if alive else "failed"}
