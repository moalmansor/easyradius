"""Talks RADIUS to our own server: "are you alive?" and a password login. RFC 2865, 2869 and 5997."""

import hashlib
import hmac
import os
import socket
from dataclasses import dataclass

ACCESS_REQUEST, ACCESS_ACCEPT, ACCESS_REJECT, ACCOUNTING_REQUEST, STATUS_SERVER = 1, 2, 3, 4, 12
USER_NAME, NAS_IDENTIFIER = 1, 32
_USER_PASSWORD, _MESSAGE_AUTHENTICATOR = 2, 80


@dataclass(frozen=True)
class Target:
    host: str
    secret: str
    port: int = 1812


def _attribute(kind: int, value: bytes) -> bytes:
    return bytes([kind, len(value) + 2]) + value


def sign(data: bytes, secret: bytes) -> bytes:
    """The authenticator of RFC 2865 (answers), RFC 2866 (reports) and RFC 5176 (commands to a router)."""
    return hashlib.md5(data + secret, usedforsecurity=False).digest()


def _hide(password: bytes, secret: bytes, authenticator: bytes) -> bytes:
    padded = password + b"\0" * (-len(password) % 16 or (16 if not password else 0))
    hidden, last = b"", authenticator
    for start in range(0, len(padded), 16):
        mask = hashlib.md5(secret + last, usedforsecurity=False).digest()
        last = bytes(a ^ b for a, b in zip(padded[start : start + 16], mask, strict=True))
        hidden += last
    return hidden


def _signature_ok(answer: bytes, request_authenticator: bytes, secret: bytes) -> bool:
    return hmac.compare_digest(sign(answer[:4] + request_authenticator + answer[20:], secret), answer[4:20])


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


@dataclass(frozen=True)
class Answer:
    code: int
    attributes: tuple[tuple[int, bytes], ...]

    def text(self, kind: int) -> str | None:
        return next((v.decode("utf-8", "replace") for k, v in self.attributes if k == kind), None)


def _attributes(answer: bytes) -> tuple[tuple[int, bytes], ...]:
    found, position = [], 20
    while position + 2 <= len(answer) and answer[position + 1] >= 2:
        found.append((answer[position], answer[position + 2 : position + answer[position + 1]]))
        position += answer[position + 1]
    return tuple(found)


def exchange(
    target: Target,
    code: int,
    attributes: tuple[tuple[int, bytes], ...],
    *,
    authenticator: bytes | None = None,
    source: str | None = None,
    sealed: bool = True,
    timeout: float = 2.0,
    tries: int = 1,
) -> Answer | None:
    """Sends one request. Returns only a correctly signed answer, or None when there is none."""
    secret = target.secret.encode()
    accounting = code == ACCOUNTING_REQUEST
    token = bytes(16) if accounting else authenticator or os.urandom(16)
    identifier = os.urandom(1)[0]
    rest = b"".join(_attribute(k, v) for k, v in attributes)

    def packet(seal: bytes) -> bytes:
        body = (_attribute(_MESSAGE_AUTHENTICATOR, seal) if sealed else b"") + rest
        return bytes([code, identifier]) + (20 + len(body)).to_bytes(2, "big") + token + body

    request = packet(hmac.new(secret, packet(bytes(16)), hashlib.md5).digest())
    if accounting:  # RFC 2866: the authenticator is a signature of the request
        token = sign(request, secret)
        request = request[:4] + token + request[20:]
    family = socket.getaddrinfo(target.host, target.port, type=socket.SOCK_DGRAM)[0]
    with socket.socket(family[0], socket.SOCK_DGRAM) as connection:
        connection.settimeout(timeout)
        if source:
            connection.bind((source, 0))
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
                and _signature_ok(answer, token, secret)
                and (accounting or _seal_ok(answer, token, secret))
            ):
                return Answer(answer[0], _attributes(answer))
    return None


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
    authenticator = os.urandom(16)
    attributes = ((NAS_IDENTIFIER, b"easyradius"),)
    if code == ACCESS_REQUEST:
        attributes += password_login(username, password, target.secret, authenticator)  # type: ignore[assignment]
    answer = exchange(
        target, code, attributes, authenticator=authenticator, sealed=sealed, timeout=timeout, tries=tries
    )
    return answer.code if answer else None


def password_login(username: str, password: str, secret: str, authenticator: bytes) -> tuple[tuple[int, bytes], ...]:
    return (USER_NAME, username.encode()), (_USER_PASSWORD, _hide(password.encode(), secret.encode(), authenticator))


def alive(target: Target, **options: float) -> bool:
    return ask(target, **options) == ACCESS_ACCEPT  # type: ignore[arg-type]


def login(target: Target, username: str, password: str, **options: float) -> int | None:
    return ask(target, ACCESS_REQUEST, username, password, **options)  # type: ignore[arg-type]
