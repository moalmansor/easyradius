"""Signs in like a router does, with the three ways that routers use. For "Test a login"."""

import hashlib
import os

from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
from cryptography.hazmat.primitives.ciphers import Cipher, modes

from agent import probe

from ...core.logins import nt_hash

MICROSOFT = 311
_CHAP_PASSWORD, _VENDOR, _CHAP_CHALLENGE = 3, 26, 60
_MS_CHALLENGE, _MS2_RESPONSE = 11, 25


def vendor(number: int, kind: int, value: bytes) -> tuple[int, bytes]:
    return _VENDOR, number.to_bytes(4, "big") + bytes([kind, len(value) + 2]) + value


def _des(key: bytes, block: bytes) -> bytes:
    bits = int.from_bytes(key, "big")
    spread = bytes(((bits >> (49 - 7 * i)) & 0x7F) << 1 for i in range(8))
    cipher = Cipher(TripleDES(spread * 3), modes.ECB()).encryptor()  # noqa: S305 # nosemgrep (RFC 2759 wants DES)
    return cipher.update(block) + cipher.finalize()


def _ms_chap2(username: str, password: str) -> tuple[tuple[int, bytes], ...]:
    """RFC 2759 and RFC 2548."""
    server, peer = os.urandom(16), os.urandom(16)
    name = username.rsplit("\\", 1)[-1].encode()
    challenge = hashlib.sha1(peer + server + name, usedforsecurity=False).digest()[:8]  # nosemgrep (RFC 2759)
    key = nt_hash(password) + bytes(5)
    response = b"".join(_des(key[i : i + 7], challenge) for i in (0, 7, 14))
    return (
        (probe.USER_NAME, username.encode()),
        vendor(MICROSOFT, _MS_CHALLENGE, server),
        vendor(MICROSOFT, _MS2_RESPONSE, bytes(2) + peer + bytes(8) + response),
    )


def _chap(username: str, password: str) -> tuple[tuple[int, bytes], ...]:
    challenge, number = os.urandom(16), os.urandom(1)
    # RFC 2865 wants MD5 for CHAP.
    digest = hashlib.md5(number + password.encode() + challenge, usedforsecurity=False).digest()  # nosemgrep
    return (
        (probe.USER_NAME, username.encode()),
        (_CHAP_PASSWORD, number + digest),
        (_CHAP_CHALLENGE, challenge),
    )


def sign_in(
    target: probe.Target,
    username: str,
    password: str,
    method: str = "pap",
    extra: tuple[tuple[int, bytes], ...] = (),
    *,
    source: str | None = None,
    sealed: bool = True,
    timeout: float = 5.0,
) -> probe.Answer | None:
    authenticator = os.urandom(16)
    login = {"chap": _chap, "mschap": _ms_chap2}.get(method)
    found = (
        login(username, password) if login else probe.password_login(username, password, target.secret, authenticator)
    )
    return probe.exchange(
        target,
        probe.ACCESS_REQUEST,
        found + extra,
        authenticator=authenticator,
        source=source,
        sealed=sealed,
        timeout=timeout,
    )
