"""How the helper starts and stops programs: with systemd, or directly inside Docker."""

import os
import signal
import subprocess
import threading
import time
from typing import Protocol

RADIUS = "freeradius"
RADIUS_USER = "freerad"
SERVICES = ("easyradius-api", "easyradius-worker", "easyradius-agent", RADIUS, "caddy", "postgresql")


def run(*command: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    """Never a shell, always a fixed program with separate arguments."""
    return subprocess.run(  # noqa: S603
        command, capture_output=True, text=True, errors="replace", timeout=timeout, check=False
    )


class Control(Protocol):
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

    def status(self) -> dict[str, str]:
        return {name: run("systemctl", "is-active", name).stdout.strip() or "unknown" for name in SERVICES}


class Container:
    """In Docker the helper is the parent of FreeRADIUS, and Caddy watches its own file."""

    def __init__(self, config_dir: str) -> None:
        self.command = ["freeradius", "-f", "-l", "stdout", "-d", config_dir]
        self.process: subprocess.Popen[bytes] | None = None
        self.lock = threading.Lock()
        threading.Thread(target=self._keep_running, daemon=True).start()

    def _start(self) -> None:
        self.process = subprocess.Popen(self.command, user=RADIUS_USER, group=RADIUS_USER, extra_groups=[])  # noqa: S603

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
