"""Six-digit codes from an authenticator app (RFC 6238)."""

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import quote

STEP = 30


def new_secret() -> bytes:
    return secrets.token_bytes(20)


def code_at(secret: bytes, step: int) -> str:
    digest = hmac.new(secret, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset : offset + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: bytes, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """The time step the code belongs to, or None. A code works once, and 30 seconds of clock error are fine."""
    current = int((now if now is not None else time.time()) // STEP)
    for step in (current, current - 1, current + 1):
        if (last_step is None or step > last_step) and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def base32(secret: bytes) -> str:
    return base64.b32encode(secret).decode()


def uri(secret: bytes, account: str) -> str:
    return f"otpauth://totp/EasyRADIUS:{quote(account)}?secret={base32(secret)}&issuer=EasyRADIUS"
