"""Tests run against a real PostgreSQL 18. ER_TEST_ADMIN_URL is a superuser of an empty server."""

import os
import secrets
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import text

ROOT = Path(__file__).parent.parent
ADMIN_URL = os.environ.get("ER_TEST_ADMIN_URL", "postgresql://postgres:super@127.0.0.1:55432/postgres")
HOST = ADMIN_URL.rsplit("@", 1)[1].split("/")[0]
PASSWORD = "purple-lamp-river-42"


STATE = Path(tempfile.mkdtemp(prefix="er-test-"))
DB_PASSWORDS = {f"ER_{r}_PASSWORD": secrets.token_hex(12) for r in ("OWNER", "APP", "RADIUS", "BACKUP")}


def _url(role: str) -> str:
    return f"postgresql://er_{role.lower()}:{DB_PASSWORDS[f'ER_{role}_PASSWORD']}@{HOST}/easyradius"


# Before the application is imported: it reads its settings once.
os.environ.update(
    ER_DATABASE_URL=_url("APP"),
    ER_OWNER_DATABASE_URL=_url("OWNER"),
    ER_RADIUS_DATABASE_URL=_url("RADIUS"),
    ER_BACKUP_DATABASE_URL=_url("BACKUP"),
    ER_STATE_DIR=str(STATE),
    ER_AGENT_SOCKET=str(STATE / "agent.sock"),
    ER_SERVER_ADDRESS="203.0.113.7",
    ER_PROXY_ADDRESS="127.0.0.1:1",
    ER_IPV6="0",
)


@pytest.fixture(scope="session", autouse=True)
def server() -> Iterator[Path]:
    (STATE / "master.key").write_bytes(secrets.token_bytes(32))
    with psycopg.connect(ADMIN_URL, autocommit=True) as db:
        db.execute("DROP DATABASE IF EXISTS easyradius WITH (FORCE)")
    roles = ROOT.parent / "packaging/database/roles.sql"
    subprocess.run(["psql", "-q", ADMIN_URL, "-f", roles], env={**os.environ, **DB_PASSWORDS}, check=True)
    from easyradius.cli import migrate
    from easyradius.core import health

    health.PATIENCE = 0  # no web server runs here
    migrate(None)  # type: ignore[arg-type]
    migrate(None)  # type: ignore[arg-type] - a second run changes nothing
    yield STATE
    shutil.rmtree(STATE)


@pytest.fixture(autouse=True)
def clean(server: Path) -> Iterator[None]:
    """Each test starts like a fresh installation."""
    from easyradius.core import config, ratelimit

    with psycopg.connect(config.config().owner_database_url.replace("+psycopg", "")) as db:
        db.execute(
            "TRUNCATE app.admins, app.settings, app.secrets, app.messages, app.message_providers, app.audit_log,"
            " app.config_versions, app.nodes, jobs.procrastinate_jobs CASCADE"
        )
        db.execute(
            "TRUNCATE app.users, app.plans, app.devices, app.unknown_devices, app.voucher_batches, app.alerts,"
            " app.bulk_operations, app.setup_progress, radius.login_events, radius.radacct,"
            " radius.radacct_archive, radius.usage_hourly, radius.usage_daily, radius.usage_totals, app.calendar_exceptions,"
            " app.scheduled_reports, app.message_templates CASCADE"
        )
        db.execute("DELETE FROM app.files")
        db.execute("DELETE FROM app.tenants WHERE slug <> 'main'")
        db.execute("DELETE FROM app.sites WHERE id <> (SELECT min(id::text)::uuid FROM app.sites)")
        db.execute("UPDATE app.sites SET name = 'Main site'")
        db.execute("UPDATE app.tenants SET name = 'My organization', time_zone = 'UTC', digits = 'western'")
    for limiter in vars(ratelimit).values():
        if isinstance(limiter, ratelimit.Limiter):
            limiter._seen.clear()
    yield


class Browser:
    """A client that behaves like our web page: cookies, CSRF value, language."""

    def __init__(self, ip: str = "198.51.100.20", language: str = "en") -> None:
        from starlette.testclient import TestClient

        from easyradius.api.app import app

        self.http = TestClient(app, base_url="https://203.0.113.7", client=(ip, 5000), raise_server_exceptions=True)
        self.http.headers["x-language"] = language

    def __call__(self, method: str, path: str, expect: int = 200, /, **json: object) -> dict:
        body = json if json or method != "GET" else None
        answer = self.http.request(method, f"/api/v1{path}", json=body)
        assert answer.status_code == expect, answer.text
        found = answer.json()
        if isinstance(found, dict) and found.get("csrf"):
            self.http.headers["x-csrf-token"] = found["csrf"]
        return found

    def sign_in(self, email: str, password: str = PASSWORD, expect: int = 200) -> dict:
        return self("POST", "/auth/login", expect, email=email, password=password)


@pytest.fixture
def browser() -> Browser:
    return Browser()


@pytest.fixture
def helper(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Plays the root helper. Shows what it was asked."""
    from easyradius.core import helper as real

    asked: list[tuple[str, dict]] = []

    def ask(action: str, timeout: float = 0, **data: object) -> dict:
        asked.append((action, data))
        return {"result": "ok", "password_wrong": {}}

    monkeypatch.setattr(real, "ask", ask)
    return asked


@pytest.fixture
def boss() -> Browser:
    """Signed in as the first super admin, made the way a real one is made."""
    from easyradius.core import system
    from easyradius.core.db import system_session

    with system_session() as db:
        code = system.new_setup_code(db)
    one = Browser()
    one("POST", "/setup/claim", setup_code=code, name="Mona", email="mona@example.com", password=PASSWORD)
    return one


def make_admin(boss: Browser, email: str, role: str) -> Browser:
    made = boss("POST", "/admins", 201, name=email.split("@", maxsplit=1)[0], email=email, role=role)
    other = Browser()
    other("POST", "/auth/reset-password", token=made["link"].split("#")[1], password=PASSWORD)
    other.sign_in(email)
    return other


def rows(sql: str, **values: object) -> list:
    from easyradius.core.db import system_session

    with system_session() as db:
        return list(db.execute(text(sql), values))
