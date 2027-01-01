"""How the passwords of users are stored, and what each form can be used for.

Secrets that FreeRADIUS must read are encrypted with a key of their own. FreeRADIUS gives this key to the database
for each connection (see the function radius.unlock), so neither the database nor a backup of it can open them."""

import os
import secrets
from uuid import UUID

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
from sqlalchemy.orm import Session

from . import system
from .md4 import md4


def key(db: Session) -> bytes:
    return bytes.fromhex(system.secret(db, "radius.login_key", secrets.token_hex(32)) or "")


def seal(value: bytes, user: UUID, key: bytes) -> bytes:
    """The id of the user is inside, so a value copied to another person does not work.

    CBC, because pgcrypto must open it and has no mode that also proves who wrote it. Whoever could change these values
    could write to the database, and could then let anybody in without them."""
    start = os.urandom(16)
    padder = PKCS7(128).padder()
    padded = padder.update(user.bytes + value) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(start)).encryptor()  # nosemgrep (see above)
    return start + cipher.update(padded) + cipher.finalize()


def unseal(value: bytes, user: UUID, key: bytes) -> bytes:
    cipher = Cipher(algorithms.AES(key), modes.CBC(value[:16])).decryptor()  # nosemgrep (see seal)
    unpadder = PKCS7(128).unpadder()
    plain = unpadder.update(cipher.update(value[16:]) + cipher.finalize()) + unpadder.finalize()
    if plain[:16] != user.bytes:
        raise ValueError("this value belongs to another user")
    return plain[16:]


def nt_hash(password: str) -> bytes:
    return md4(password.encode("utf-16-le"))
