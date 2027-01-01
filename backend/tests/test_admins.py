import pytest
from conftest import PASSWORD, Browser, make_admin, rows

from easyradius.api.app import app


def confirm(one):
    one("POST", "/auth/confirm-password", password=PASSWORD)


# What a role may open, and the answer for everybody else. New addresses must be added here.
PUBLIC = {
    "/setup", "/setup/claim", "/auth/login", "/auth/second-factor", "/auth/forgot-password",
    "/auth/check-link", "/auth/reset-password",
}  # fmt: skip
SIGNED_IN = {
    "/me", "/me/password", "/me/two-factor", "/me/two-factor/start", "/me/sessions", "/me/sessions/{session_id}",
    "/auth/logout", "/auth/confirm-password",
}  # fmt: skip
NEEDS = {
    "/health": {"read_only", "helpdesk", "admin", "super_admin"},
    "/audit-log": {"admin", "super_admin"},
    "/admins": {"super_admin"},
    "/admins/{admin_id}": {"super_admin"},
    "/admins/{admin_id}/link": {"super_admin"},
    "/admins/{admin_id}/two-factor": {"super_admin"},
    "/settings/organization": {"super_admin"},
    "/settings/security": {"super_admin"},
    "/settings/providers/email": {"super_admin"},
    "/settings/providers/email/test": {"super_admin"},
    "/certificates/web": {"super_admin"},
}


def every_call():
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield path.removeprefix("/api/v1"), method.upper()


def test_every_address_is_listed():
    assert {path for path, _ in every_call()} == PUBLIC | SIGNED_IN | set(NEEDS)


def test_nothing_opens_without_sign_in(browser):
    for path, method in every_call():
        if path not in PUBLIC:
            real = path.replace("{admin_id}", "0" * 8 + "-0000-0000-0000-" + "0" * 12).replace("{session_id}", "1")
            answer = browser.http.request(method, f"/api/v1{real}", json={})
            assert answer.status_code == 401, (method, path, answer.text)


@pytest.mark.parametrize("role", ["read_only", "helpdesk", "admin"])
def test_roles(boss, role):
    one = make_admin(boss, "other@example.com", role)
    confirm(one)
    for path, method in every_call():
        if path in NEEDS and role not in NEEDS[path]:
            real = path.replace("{admin_id}", one("GET", "/me")["id"])
            answer = one.http.request(method, f"/api/v1{real}", json={})
            assert answer.status_code == 403, (method, path, answer.text)
            assert answer.json()["code"] == "not_allowed"
    assert one("GET", "/health")


def test_important_changes_need_the_password_again(boss):
    rows("UPDATE app.admin_sessions SET reauthenticated_at = now() - interval '6 minutes' RETURNING 1")
    data = {"name": "A", "email": "a@example.com", "role": "admin"}
    assert boss("POST", "/admins", 403, **data)["code"] == "password_again"
    assert boss("POST", "/auth/confirm-password", 403, password="no")["code"] == "wrong_password"
    confirm(boss)
    boss("POST", "/admins", 201, **data)


def test_invitation(boss):
    made = boss("POST", "/admins", 201, name="Ali", email="ali@example.com", role="admin", language="ar")
    assert made["sent"] is False
    assert made["link"].startswith("https://203.0.113.7/welcome#")
    assert made["admin"]["waiting"] is True
    Browser().sign_in("ali@example.com", "", 422)
    Browser().sign_in("ali@example.com", "anything", 401)
    again = boss("POST", f"/admins/{made['admin']['id']}/link")
    one = Browser()
    one("POST", "/auth/reset-password", 422, token=made["link"].split("#")[1], password=PASSWORD)  # replaced
    one("POST", "/auth/reset-password", token=again["link"].split("#")[1], password=PASSWORD)
    one.sign_in("ali@example.com")
    assert boss("POST", "/admins", 409, name="B", email="ALI@example.com", role="admin")["code"] == "email_in_use"


def test_links_ignore_a_foreign_host(boss):
    boss.http.headers["host"] = "198.51.100.99"  # a plain address is accepted, but never used for a link
    made = boss("POST", "/admins", 201, name="Ali", email="ali@example.com", role="admin")
    assert made["link"].startswith("https://") and "198.51.100.99" not in made["link"]
    boss.http.headers["host"] = "evil.example"
    assert boss("GET", "/me", 422)["code"] == "unknown_address"


def test_the_last_super_admin_stays(boss):
    me = boss("GET", "/me")["id"]
    for change in ({"role": "admin"}, {"disabled": True}):
        assert boss("PATCH", f"/admins/{me}", 409, **change)["code"] == "not_yourself"
    boss("DELETE", f"/admins/{me}", 409)
    two = make_admin(boss, "two@example.com", "super_admin")
    confirm(two)
    two("PATCH", f"/admins/{me}", role="helpdesk")
    boss("GET", "/me", 401)  # a new role starts with a new sign-in
    two("DELETE", f"/admins/{me}")


def test_waiting_super_admin_does_not_count(boss):
    """An invited super admin without a password cannot rescue the system."""
    made = boss("POST", "/admins", 201, name="X", email="x@example.com", role="super_admin")
    two = make_admin(boss, "two@example.com", "super_admin")
    confirm(two)
    two("DELETE", f"/admins/{boss('GET', '/me')['id']}")
    assert made["admin"]["waiting"]


def test_disabled_admin(boss):
    one = make_admin(boss, "other@example.com", "admin")
    target = one("GET", "/me")["id"]
    boss("PATCH", f"/admins/{target}", disabled=True)
    one("GET", "/me", 401)
    one.sign_in("other@example.com", PASSWORD, 401)
    assert boss("POST", f"/admins/{target}/link", 422)["code"] == "admin_disabled"
    boss("PATCH", f"/admins/{target}", disabled=False)
    one.sign_in("other@example.com")


def test_audit_log(boss):
    make_admin(boss, "other@example.com", "admin")
    boss(
        "PATCH",
        "/settings/organization",
        name="School",
        time_zone="Asia/Baghdad",
        default_language="ar",
        digits="arabic",
    )
    found = boss("GET", "/audit-log")["items"]
    assert [e["action"] for e in found] == [
        "settings.changed", "login.ok", "password.changed", "admin.created", "setup.claimed",
    ]  # fmt: skip
    assert found[0]["changes"]["name"] == {"from": "My organization", "to": "School"}
    assert found[0]["ip"] == "198.51.100.20"
    page = boss("GET", "/audit-log?limit=2")
    following = boss("GET", f"/audit-log?limit=2&cursor={page['next_cursor']}")
    assert [e["id"] for e in page["items"] + following["items"]] == [e["id"] for e in found[:4]]
    assert len(boss("GET", "/audit-log?action=admin.")["items"]) == 1
    assert boss("GET", "/audit-log?q=%25")["items"] == []


def test_audit_export_is_safe_in_spreadsheets(boss):
    boss("POST", "/admins", 201, name="=1+1", email="f@example.com", role="admin")
    text = boss.http.get("/api/v1/audit-log?format=csv").text
    assert "'=1+1" in text
    assert ",=1+1" not in text


def test_audit_log_cannot_be_changed(boss):
    from sqlalchemy.exc import ProgrammingError

    for sql in ("UPDATE app.audit_log SET action = 'x'", "DELETE FROM app.audit_log", "TRUNCATE app.audit_log"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            rows(sql)
