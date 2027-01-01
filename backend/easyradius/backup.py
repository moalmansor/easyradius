"""Encrypted backups: database, keys, configuration and certificates in one file.

Layout: b"EASYRADIUS1" · 16 bytes salt · then chunks of 4 bytes length + AES-256-GCM data.
The nonce is the number of the chunk. The last chunk is marked, so a cut file is noticed.
"""

import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .core.config import config

MAGIC = b"EASYRADIUS1"
CHUNK = 4 * 1024 * 1024
FILES = ("master.key", "web")  # everything else can be built again
LAST, MORE = b"last", b"more"


def _tool(name: str) -> str:
    """The tools of the right PostgreSQL version: a server can have older ones, too."""
    path = Path("/usr/lib/postgresql/18/bin") / name
    return str(path) if path.exists() else name


class BackupError(Exception):
    """The message is for the person at the keyboard."""


def _key(password: str, salt: bytes) -> bytes:
    return hash_secret_raw(
        password.encode(), salt, time_cost=3, memory_cost=64 * 1024, parallelism=1, hash_len=32, type=Type.ID
    )


def _nonce(number: int) -> bytes:
    return number.to_bytes(12, "big")


def encrypt_file(source: Path, target: Path, password: str) -> None:
    salt = os.urandom(16)
    cipher = AESGCM(_key(password, salt))
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with source.open("rb") as plain, os.fdopen(descriptor, "wb") as out:
        out.write(MAGIC + salt)
        number, block = 0, plain.read(CHUNK)
        while True:
            following = plain.read(CHUNK)
            data = cipher.encrypt(_nonce(number), block, MORE if following else LAST)
            out.write(len(data).to_bytes(4, "big") + data)
            if not following:
                break
            number, block = number + 1, following
        out.flush()
        os.fsync(out.fileno())


def _chunks(source: Path, password: str) -> Iterator[bytes]:
    with source.open("rb") as file:
        if file.read(len(MAGIC)) != MAGIC:
            raise BackupError("This file is not an EasyRADIUS backup.")
        cipher = AESGCM(_key(password, file.read(16)))
        size, number = file.read(4), 0
        while size:
            data = file.read(int.from_bytes(size, "big"))
            size = file.read(4)
            try:
                yield cipher.decrypt(_nonce(number), data, MORE if size else LAST)
            except InvalidTag:
                raise BackupError("The backup password is wrong, or the file is damaged.") from None
            number += 1


def _dump(target: Path) -> None:
    url = config().backup_database_url
    command = [_tool("pg_dump"), "--format=custom", "--no-owner", "--dbname", url, "--file", str(target)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode:
        raise BackupError(f"The database could not be saved: {done.stderr.strip()[-300:]}")


def create(folder: Path, password: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    now = datetime.now(UTC)
    target = folder / f"easyradius-{now:%Y%m%d-%H%M%S}.erb"
    with tempfile.TemporaryDirectory(dir=folder) as work_name:
        work = Path(work_name)
        _dump(work / "database.dump")
        about = {"version": version("easyradius"), "made_at": now.isoformat()}
        packed = work / "backup.tar"
        with tarfile.open(packed, "w") as tar:
            content = json.dumps(about).encode()
            info = tarfile.TarInfo("about.json")
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
            tar.add(work / "database.dump", "database.dump")
            for name in FILES:
                path = config().state_dir / name
                if path.exists():
                    tar.add(path, f"state/{name}")
        encrypt_file(packed, target, password)
    return target


def unpack(source: Path, password: str, work: Path) -> dict[str, str]:
    """Checks the whole file before anything on the server is touched."""
    packed = work / "backup.tar"
    with packed.open("wb") as out:
        for block in _chunks(source, password):
            out.write(block)
    with tarfile.open(packed) as tar:
        tar.extractall(work, filter="data")
    about: dict[str, str] = json.loads((work / "about.json").read_text())
    found, mine = (tuple(int(p) for p in v.split(".")[:2]) for v in (about["version"], version("easyradius")))
    if found > mine:
        raise BackupError(f"This backup was made by a newer version ({about['version']}). Update first.")
    return about


def put_back(work: Path) -> None:
    """Replaces the database content and the files. The caller stops the programs first."""
    url = config().owner_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    clear = "DROP SCHEMA IF EXISTS app, radius, jobs CASCADE"
    steps = (
        [_tool("psql"), "--dbname", url, "--quiet", "--set=ON_ERROR_STOP=1", "--command", clear],
        [_tool("pg_restore"), "--no-owner", "--exit-on-error", "--single-transaction", "--dbname", url,
         "--use-list", str(work / "list"), str(work / "database.dump")],
    )  # fmt: skip
    listing = subprocess.run(  # noqa: S603
        [_tool("pg_restore"), "--list", str(work / "database.dump")],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    # Extensions stay as they are: only the database administrator may change them.
    (work / "list").write_text("\n".join(x for x in listing.splitlines() if "EXTENSION" not in x) + "\n")
    for command in steps:
        done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
        if done.returncode:
            raise BackupError(f"The database could not be restored: {done.stderr.strip()[-600:]}")
    for name in FILES:
        saved, target = work / "state" / name, config().state_dir / name
        if saved.is_dir():
            _copy_tree(saved, target)
        elif saved.exists():
            _copy(saved, target)


def _copy(saved: Path, target: Path) -> None:
    like = target if target.exists() else target.parent
    owner = like.stat()
    temporary = target.with_name(f".{target.name}.new")
    shutil.copyfile(saved, temporary)
    temporary.chmod(0o640)
    os.chown(temporary, owner.st_uid, owner.st_gid)
    temporary.replace(target)


def _copy_tree(saved: Path, target: Path) -> None:
    target.mkdir(mode=0o750, exist_ok=True)
    for path in sorted(saved.rglob("*")):
        place = target / path.relative_to(saved)
        if path.is_dir():
            if not place.exists():
                place.mkdir(mode=0o750)
                owner = target.stat()
                os.chown(place, owner.st_uid, owner.st_gid)
        else:
            _copy(path, place)
