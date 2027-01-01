"""Admin passwords: Argon2id, at least 12 characters, and none that attackers try first."""

import re
from functools import cache
from importlib.resources import files

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .errors import AppError

MIN_LENGTH = 12
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=1)


@cache
def _common() -> frozenset[str]:
    text = files("easyradius").joinpath("data/common-passwords.txt").read_text(encoding="utf-8")
    return frozenset(line for line in text.splitlines() if line and not line.startswith("#"))


def _without_ending(plain: str) -> str:
    """Without the digits and signs at the end: "sunshine2027!" is as easy to guess as "sunshine"."""
    end = len(plain)
    while end and re.match(r"[\d\W_]", plain[end - 1]):
        end -= 1
    return plain[:end]


def check_policy(password: str, *personal: str) -> None:
    plain = password.casefold()
    if len(password) < MIN_LENGTH:
        raise AppError("password_too_short", field="password", minimum=MIN_LENGTH)
    core = _without_ending(plain)
    if plain in _common() or core in _common() or len(set(plain)) < 5:
        raise AppError("password_too_common", field="password")
    parts = [p for value in personal for p in re.split(r"[\s@.]+", value.casefold()) if len(p) >= 4]
    if any(p in plain and len(plain) - len(p) < 8 for p in parts):
        raise AppError("password_personal", field="password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


@cache
def _dummy() -> str:
    return _hasher.hash("nobody has this password")


def verify(password: str, stored: str | None) -> bool:
    """Takes the same time whether or not the account exists."""
    try:
        return _hasher.verify(stored or _dummy(), password) and stored is not None
    except VerifyMismatchError, InvalidHashError:
        return False


def outdated(stored: str) -> bool:
    return _hasher.check_needs_rehash(stored)
