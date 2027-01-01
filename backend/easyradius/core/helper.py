"""Asks the root helper (`agent`) to do one of its few actions."""

import json
import socket
from typing import Any

from .config import config
from .errors import AppError


def ask(action: str, timeout: float = 150.0, **data: Any) -> dict[str, Any]:
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(timeout)
            connection.connect(str(config().agent_socket))
            connection.sendall(json.dumps({"action": action, "data": data}).encode() + b"\n")
            with connection.makefile("rb") as answer:
                line = answer.readline()
        found: dict[str, Any] = json.loads(line)
    except (OSError, ValueError) as error:
        raise AppError("helper_unavailable", technical=str(error)) from error
    return found
