"""Talks RADIUS to our own server: "are you alive?" and a password login. RFC 2865, 2869 and 5997."""

import hashlib
import hmac
import os
import socket
from dataclasses import dataclass

ACCESS_REQUEST, ACCESS_ACCEPT, ACCESS_REJECT, STATUS_SERVER = 1, 2, 3, 12
_USER_NAME, _USER_PASSWORD, _NAS_IDENTIFIER, _MESSAGE_AUTHENTICATOR = 1, 2, 32, 80


@dataclass(frozen=True)
class Target:
    host: str
    secret: str
    port: int = 1812


def _attribute(kind: int, value: bytes) -> bytes:
    return bytes([kind, len(value) + 2]) + value


def _hide(password: bytes, secret: bytes, authenticator: bytes) -> bytes:
    padded = password + b"\0" * (-len(password) % 16 or (16 if not password else 0))
    hidden, last = b"", authenticator
    for start in range(0, len(padded), 16):
        mask = hashlib.md5(secret + last, usedforsecurity=False).digest()
        last = bytes(a ^ b for a, b in zip(padded[start : start + 16], mask, strict=True))
        hidden += last
    return hidden


def _signature_ok(answer: bytes, request_authenticator: bytes, secret: bytes) -> bool:
    expected = hashlib.md5(answer[:4] + request_authenticator + answer[20:] + secret, usedforsecurity=False).digest()
    return hmac.compare_digest(expected, answer[4:20])


def _seal_ok(answer: bytes, request_authenticator: bytes, secret: bytes) -> bool:
    """The answer must carry a correct Message-Authenticator (protection against BlastRADIUS)."""
    position = 20
    while position + 2 <= len(answer):
        size = answer[position + 1]
        if size < 2:
            return False
        if answer[position] == _MESSAGE_AUTHENTICATOR and size == 18:
            start = position + 2
            blank = answer[:4] + request_authenticator + answer[20:start] + bytes(16) + answer[start + 16 :]
            wanted = hmac.new(secret, blank, hashlib.md5).digest()
            return hmac.compare_digest(wanted, answer[start : start + 16])
        position += size
    return False


def ask(
    target: Target,
    code: int = STATUS_SERVER,
    username: str = "",
    password: str = "",
    *,
    sealed: bool = True,
    timeout: float = 2.0,
    tries: int = 1,
) -> int | None:
    """Returns the code of a correctly signed answer, or None when there is none."""
    secret = target.secret.encode()
    authenticator = os.urandom(16)
    attributes = _attribute(_NAS_IDENTIFIER, b"easyradius")
    if code == ACCESS_REQUEST:
        attributes += _attribute(_USER_NAME, username.encode())
        attributes += _attribute(_USER_PASSWORD, _hide(password.encode(), secret, authenticator))
    identifier = os.urandom(1)[0]

    def packet(seal: bytes) -> bytes:
        body = (_attribute(_MESSAGE_AUTHENTICATOR, seal) if sealed else b"") + attributes
        return bytes([code, identifier]) + (20 + len(body)).to_bytes(2, "big") + authenticator + body

    request = packet(hmac.new(secret, packet(bytes(16)), hashlib.md5).digest())
    family = socket.getaddrinfo(target.host, target.port, type=socket.SOCK_DGRAM)[0]
    with socket.socket(family[0], socket.SOCK_DGRAM) as connection:
        connection.settimeout(timeout)
        connection.connect(family[4])
        for _ in range(tries):
            try:
                connection.send(request)
                answer = connection.recv(4096)
            except OSError:
                continue
            if (
                len(answer) >= 20
                and answer[1] == identifier
                and _signature_ok(answer, authenticator, secret)
                and _seal_ok(answer, authenticator, secret)
            ):
                return answer[0]
    return None


def alive(target: Target, **options: float) -> bool:
    return ask(target, **options) == ACCESS_ACCEPT  # type: ignore[arg-type]


def login(target: Target, username: str, password: str, **options: float) -> int | None:
    return ask(target, ACCESS_REQUEST, username, password, **options)  # type: ignore[arg-type]
