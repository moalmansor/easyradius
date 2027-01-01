"""One organization never sees another, even when a query forgets to ask."""

from uuid import UUID

import pytest
from conftest import PASSWORD, Browser, rows
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from easyradius.core.db import engine, tenant_session
from easyradius.core.passwords import hash_password


@pytest.fixture
def other(boss) -> tuple[UUID, str]:
    tenant = rows("INSERT INTO app.tenants (name, slug) VALUES ('Other', 'other') RETURNING id")[0][0]
    admin = rows(
        "INSERT INTO app.admins (tenant_id, role_key, name, email, password_hash)"
        " VALUES (:t, 'super_admin', 'Omar', 'omar@example.com', :p) RETURNING id",
        t=tenant, p=hash_password(PASSWORD),
    )[0][0]  # fmt: skip
    return tenant, str(admin)


def test_rows_of_others_are_invisible(other):
    tenant, _ = other
    tables = ["admins", "sites", "settings", "secrets", "messages", "message_providers", "one_time_tokens", "audit_log"]
    with tenant_session(tenant) as db:
        assert db.scalar(text("SELECT count(*) FROM app.admins")) == 1
        for table in tables:
            strange = db.scalar(
                text(f"SELECT count(*) FROM app.{table} WHERE tenant_id IS DISTINCT FROM :t"), {"t": tenant}
            )
            assert strange == 0, table
        assert db.scalar(text("SELECT count(*) FROM app.admin_sessions")) == 0
        assert db.scalar(text("SELECT count(*) FROM app.tenants")) == 1


def test_scope_survives_a_commit(other):
    with tenant_session(other[0]) as db:
        db.execute(text("SELECT 1"))
        db.commit()
        assert db.scalar(text("SELECT count(*) FROM app.admins")) == 1


def test_writing_for_others_is_refused(other):
    main = rows("SELECT id FROM app.tenants WHERE slug = 'main'")[0][0]
    with pytest.raises(ProgrammingError, match="row-level security"), tenant_session(other[0]) as db:
        db.execute(text("INSERT INTO app.sites (tenant_id, name) VALUES (:t, 'x')"), {"t": main})


def test_without_a_scope_nothing_is_visible(other):
    with engine().connect() as db:
        for table in ("admins", "tenants", "settings", "audit_log"):
            assert db.scalar(text(f"SELECT count(*) FROM app.{table}")) == 0


def test_the_interface_keeps_them_apart(boss, other):
    omar = Browser()
    omar.sign_in("omar@example.com")
    mine = boss("GET", "/me")["id"]
    assert [a["email"] for a in omar("GET", "/admins")] == ["omar@example.com"]
    for method, path in (("PATCH", ""), ("DELETE", ""), ("POST", "/link"), ("DELETE", "/two-factor")):
        omar(method, f"/admins/{mine}{path}", 404, **({"name": "x"} if method == "PATCH" else {}))
    assert {e["actor"] for e in omar("GET", "/audit-log")["items"]} == {"Omar (omar@example.com)"}
    # An email belongs to one person on the whole server.
    assert omar("POST", "/admins", 409, name="M", email="mona@example.com", role="admin")["code"] == "email_in_use"


def test_database_roles():
    flags = dict(
        rows("SELECT rolname, rolsuper OR rolbypassrls OR rolcreaterole FROM pg_roles WHERE rolname LIKE 'er_%'")
    )
    assert flags == {"er_app": False, "er_owner": False, "er_radius": False, "er_backup": True}
    may = rows(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname IN ('app', 'radius') AND has_function_privilege('er_radius', p.oid, 'EXECUTE')"
    )
    assert sorted(r[0] for r in may) == [
            "account", "authorize", "counter", "older_method", "precheck", "refused", "system_login", "unknown_device",
        ]  # fmt: skip
    tables = rows(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname IN ('app', 'jobs')"
        " AND c.relkind IN ('r', 'p') AND has_table_privilege('er_radius', c.oid, 'SELECT')"
    )
    assert tables == []


def test_every_tenant_table_has_a_policy():
    missing = rows(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id'"
        " WHERE n.nspname = 'app' AND c.relkind IN ('r', 'p') AND NOT c.relispartition AND NOT c.relrowsecurity"
    )
    assert missing == []


def test_people_plans_routers_and_vouchers_stay_apart(boss, other, helper):
    """Omar belongs to another organization and knows every id of ours."""
    plan = boss("POST", "/plans", 201, name="Staff")["id"]
    user = boss("POST", "/users", 201, username="lina", full_name="Lina", plan_id=plan)["user"]["id"]
    device = boss("POST", "/devices", 201, name="Gate", address="192.168.7.1", brand="mikrotik")
    boss("POST", "/voucher-batches", 201, plan_id=plan, quantity=2)
    voucher = boss("GET", "/vouchers")["items"][0]
    batch = boss("GET", "/voucher-batches")[0]["id"]
    site = device["site_id"]
    change = boss("POST", "/users/bulk", action="pause", ids=[user], confirm=1)["id"]

    rows("INSERT INTO app.sites (tenant_id, name) VALUES (:t, 'Omar site') RETURNING id", t=other[0])
    omar = Browser()
    omar.sign_in("omar@example.com")
    for path in ("/plans", "/devices", "/voucher-batches"):
        assert omar("GET", path) == [], path
    for path in ("/users", "/vouchers"):
        assert omar("GET", path)["total"] == 0, path
    for word in ("lina", "gate", "staff", voucher["code"]):
        assert omar("GET", f"/search?q={word}") == []
    assert [s["name"] for s in omar("GET", "/sites")] == ["Omar site"]
    for method, path, body in (
        ("GET", f"/users/{user}", {}),
        ("PATCH", f"/users/{user}", {"full_name": "x"}),
        ("POST", f"/users/{user}/reset-password", {"kind": "normal"}),
        ("POST", f"/users/{user}/extend", {"days": 7}),
        ("PUT", f"/users/{user}/overrides", {"down_kbps": 1000, "up_kbps": None, "max_devices": None, "unlimited": []}),
        ("GET", f"/users/{user}/logins", {}),
        ("GET", f"/plans/{plan}", {}),
        ("PATCH", f"/plans/{plan}", {"name": "x"}),
        ("POST", f"/plans/{plan}/remove", {}),
        ("GET", f"/devices/{device['id']}", {}),
        ("PATCH", f"/devices/{device['id']}", {"name": "x"}),
        ("DELETE", f"/devices/{device['id']}", {}),
        ("GET", f"/devices/{device['id']}/guide", {}),
        ("PATCH", f"/sites/{site}", {"name": "x"}),
        ("DELETE", f"/sites/{site}", {}),
        ("GET", f"/voucher-batches/{batch}/print", {}),
    ):
        answer = omar.http.request(method, f"/api/v1{path}", json=body if method != "GET" else None)
        assert answer.status_code == 404, (method, path, answer.text)
    assert omar("POST", f"/undo/{change}", 409)["code"] == "nothing_to_undo"
    # Our ids inside a request of his: refused, or nobody is found.
    assert omar("POST", "/users", 404, username="spy", plan_id=plan)["code"]
    assert omar("POST", "/voucher-batches", 404, plan_id=plan, quantity=1)["code"]
    assert boss("GET", f"/users/{user}")["status"] == "paused"
    assert boss("GET", f"/devices/{device['id']}")["name"] == "Gate"
