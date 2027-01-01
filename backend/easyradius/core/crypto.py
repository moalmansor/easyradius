"""Encryption of secrets at rest, and random values. The master key never enters the database."""

import hashlib
import os
import secrets
from functools import cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import config

_FORMAT = b"\x01"
# No 0/O, 1/l/I and similar pairs, so that people can type what they read.
READABLE = "abcdefghjkmnpqrstuvwxyz23456789"


@cache
def _master_key() -> bytes:
    key = config().master_key_file.read_bytes()
    if len(key) != 32:
        raise RuntimeError("The master key file is damaged: it must have exactly 32 bytes.")
    return key


def encrypt(value: bytes, bound_to: str) -> bytes:
    """`bound_to` names the table, column and row, so a value copied to another place cannot be read."""
    nonce = os.urandom(12)
    return _FORMAT + nonce + AESGCM(_master_key()).encrypt(nonce, value, bound_to.encode())


def decrypt(value: bytes, bound_to: str) -> bytes:
    if value[:1] != _FORMAT:
        raise ValueError("unknown format of an encrypted value")
    return AESGCM(_master_key()).decrypt(value[1:13], value[13:], bound_to.encode())


def random_id() -> bytes:
    """Ids that must be known before the row is written, because its secrets are bound to them."""
    return os.urandom(16)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> bytes:
    """For long random values only; passwords use Argon2id."""
    return hashlib.sha256(token.encode()).digest()


def readable_code(groups: int, size: int) -> str:
    return "-".join("".join(secrets.choice(READABLE) for _ in range(size)) for _ in range(groups))
