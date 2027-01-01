"""Listens on a local socket. Only root and the EasyRADIUS account may connect."""

import json
import logging
import os
import pwd
import shutil
import socket
import socketserver
import struct
from pathlib import Path
from typing import Any

from .actions import Actions, Refused
from .services import Container, Control, Systemd

LIMIT = 20_000_000
log = logging.getLogger("easyradius-agent")


class Handler(socketserver.StreamRequestHandler):
    server: Server

    def handle(self) -> None:
        raw = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        _pid, uid, _gid = struct.unpack("3i", raw)
        if uid not in self.server.allowed:
            log.warning("refused a connection from user id %s", uid)
            return
        line = self.rfile.readline(LIMIT)
        answer: dict[str, Any]
        action = "?"
        try:
            request = json.loads(line)
            action = str(request["action"])
            data = request.get("data") or {}
            if not isinstance(data, dict):
                raise Refused("data must be an object")
            answer = self.server.actions.handle(action, data)
        except Refused as error:
            answer = {"result": "refused", "output": str(error)}
        except ValueError, KeyError, TypeError:
            answer = {"result": "refused", "output": "the request is not valid"}
        except Exception:
            log.exception("%s failed", action)
            answer = {"result": "error", "output": "see the log of easyradius-agent"}
        log.info("%s from user id %s: %s", action, uid, answer.get("result"))
        self.wfile.write(json.dumps(answer).encode() + b"\n")


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, actions: Actions, allowed: set[int], group: str) -> None:
        path.unlink(missing_ok=True)
        self.actions = actions
        self.allowed = allowed
        super().__init__(str(path), Handler)
        path.chmod(0o660)
        shutil.chown(path, group=group)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    env = os.environ.get
    state = Path(env("ER_STATE_DIR", "/etc/easyradius"))
    docker = env("ER_AGENT_MODE") == "docker"
    control: Control = Container(str(state / "radius" / "active")) if docker else Systemd()
    actions = Actions(
        state,
        control,
        group="freerad",
        web_group=env("ER_WEB_GROUP", "caddy"),
        proxy=env("ER_PROXY_ADDRESS", "127.0.0.1:443"),
        api=env("ER_API_UPSTREAM", "unix//run/easyradius/api.sock"),
    )
    if docker and (state / "radius" / "active").exists():
        control.restart_radius()
    account = env("ER_ACCOUNT", "easyradius")
    allowed = {0, pwd.getpwnam(account).pw_uid}
    socket_path = Path(env("ER_AGENT_SOCKET", "/run/easyradius-agent/agent.sock"))
    with Server(socket_path, actions, allowed, account) as server:
        log.info("ready")
        server.serve_forever()


if __name__ == "__main__":
    main()
