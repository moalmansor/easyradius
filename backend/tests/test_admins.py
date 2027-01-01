import re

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
BOSS = ("super_admin",)
ADMINS = ("admin", "super_admin")
HELPERS = ("helpdesk", "admin", "super_admin")
ALL = ("read_only", "helpdesk", "admin", "super_admin")
NEEDS = {
    BOSS: """
        GET /admins, POST /admins, PATCH /admins/{admin_id}, DELETE /admins/{admin_id}, POST /admins/{admin_id}/link,
        DELETE /admins/{admin_id}/two-factor, GET /settings/organization, PATCH /settings/organization,
        PUT /settings/organization/logo, DELETE /settings/organization/logo, GET /settings/server,
        PUT /settings/server, GET /settings/security, PATCH /settings/security, GET /settings/providers/email,
        PUT /settings/providers/email, POST /settings/providers/email/test, GET /certificates/web,
        POST /certificates/web, GET /setup/steps, PUT /setup/steps/{step}, POST /setup/finish, POST /setup/restart,
        PUT /checklist/{item}, PUT /settings/connections, GET /settings/providers/sms, PUT /settings/providers/sms,
        DELETE /settings/providers/sms, POST /settings/providers/sms/test""",
    ADMINS: """
        GET /audit-log, POST /plans, PATCH /plans/{plan_id}, POST /plans/{plan_id}/default,
        POST /plans/{plan_id}/duplicate, POST /plans/{plan_id}/remove, POST /devices, PATCH /devices/{device_id},
        DELETE /devices/{device_id}, POST /devices/{device_id}/restore, POST /devices/{device_id}/new-password,
        POST /devices/{device_id}/allow-older, GET /devices/{device_id}/guide,
        PUT /devices/{device_id}/router-steps/server-down, POST /unknown-devices/{address}/dismiss, POST /sites,
        PATCH /sites/{site_id}, DELETE /sites/{site_id}, POST /users, PATCH /users/{user_id},
        PUT /users/{user_id}/overrides, POST /users/bulk, GET /users/import/template, POST /users/import,
        POST /users/import/{operation_id}/apply, POST /users/year-change, POST /users/year-change/{operation_id}/apply,
        PUT /settings/vouchers, POST /calendar, PUT /calendar/{day_id}, DELETE /calendar/{day_id},
        POST /calendar/read-file, POST /scheduled-reports, PUT /scheduled-reports/{report_id},
        DELETE /scheduled-reports/{report_id}, GET /settings/messages, PUT /settings/messages, GET /message-templates,
        PUT /message-templates, POST /message-templates/reset, POST /message-templates/preview, GET /messages""",
    HELPERS: """
        POST /users/{user_id}/reset-password, POST /users/{user_id}/extend, POST /undo/{operation},
        POST /voucher-batches, GET /voucher-batches/{batch_id}/print, POST /vouchers/cancel, POST /tools/test-login,
        GET /devices/{device_id}/check, POST /alerts/{alert_id}/resolve, POST /sessions/{number}/disconnect,
        POST /sessions/{number}/speed, POST /users/{user_id}/add-allowance, POST /users/{user_id}/reset-usage,
        POST /users/{user_id}/disconnect""",
    ALL: """
        GET /health, GET /dashboard, GET /alerts, GET /search, GET /checklist, GET /users, GET /users/{user_id},
        GET /users/{user_id}/logins, GET /plans, GET /plans/templates, GET /plans/{plan_id},
        GET /plans/{plan_id}/device-support, GET /brands, GET /brands/{key}/logo, GET /sites, GET /devices,
        GET /devices/{device_id}, GET /devices/{device_id}/router-steps/server-down, GET /unknown-devices,
        GET /voucher-batches, GET /vouchers, GET /settings/vouchers, GET /settings/connections,
        GET /settings/organization/logo, GET /calendar, GET /sessions/live, GET /sessions/history, GET /logins,
        GET /users/{user_id}/usage, GET /users/{user_id}/devices, GET /reports/{key}, GET /reports/{key}/file,
        GET /scheduled-reports""",
}
ROLES = {call.strip(): roles for roles, calls in NEEDS.items() for call in calls.split(",")}
ID = "00000000-0000-0000-0000-000000000000"


def every_call():
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield path.removeprefix("/api/v1"), method.upper()


def real(path, **values):
    values = {
        "session_id": "1",
        "key": "mikrotik",
        "number": "1",
        "address": "192.0.2.1",
        "step": "plan",
        "item": "test",
    } | values
    return re.sub(r"{(\w+)}", lambda m: values.get(m[1], ID), path)


def test_every_address_is_listed():
    assert {f"{m} {p}" for p, m in every_call() if p not in PUBLIC | SIGNED_IN} == set(ROLES)


def test_nothing_opens_without_sign_in(browser):
    for path, method in every_call():
        if path not in PUBLIC:
            answer = browser.http.request(method, f"/api/v1{real(path)}", json={})
            assert answer.status_code == 401, (method, path, answer.text)


@pytest.mark.parametrize("role", ["read_only", "helpdesk", "admin"])
def test_roles(boss, role):
    one = make_admin(boss, "other@example.com", role)
    confirm(one)
    me = one("GET", "/me")["id"]
    for call, roles in ROLES.items():
        method, path = call.split(" ")
        path = path.replace("/reports/{key}", "/reports/usage_day")
        if role not in roles:
            answer = one.http.request(method, f"/api/v1{real(path, admin_id=me)}", json={})
            assert answer.status_code == 403, (method, path, answer.text)
            assert answer.json()["code"] == "not_allowed"
        elif method == "GET":
            answer = one.http.request(
                method, f"/api/v1{real(path)}", params={"q": "a", "since": "2027-01-01T00:00:00Z"}
            )
            assert answer.status_code in {200, 404, 503}, (method, path, answer.text)


def test_important_changes_need_the_password_again(boss):
    rows("UPDATE app.admin_sessions SET reauthenticated_at = now() - interval '6 minutes' RETURNING 1")
    data = {"name": "A", "email": "a@example.com", "role": "admin"}
    assert boss("POST", "/admins", 403, **data)["code"] == "password_again"
    assert boss("POST", "/auth/confirm-password", 403, password="no")["code"] == "wrong_password"
    confirm(boss)
    boss("POST", "/admins", 201, **data)


def test_router_passwords_stay_visible_for_15_minutes(boss, helper):
    """The admin types their own password once. Every view is recorded, and no refused one is."""
    made = boss("POST", "/devices", 201, name="Gate", address="192.168.9.1", brand="mikrotik")
    guide = f"/devices/{made['id']}/guide"

    def typed(ago: str) -> None:
        rows(f"UPDATE app.admin_sessions SET reauthenticated_at = {ago} RETURNING 1")

    def views() -> int:
        return rows("SELECT count(*) FROM app.audit_log WHERE action = 'device.password_shown'")[0][0]

    typed("now() - interval '14 minutes'")
    first = boss("GET", guide)
    assert first["password"] and views() == 1
    assert 30 < first["visible_seconds"] <= 60
    # Looking does not make the time longer, and important changes still need the newer password.
    assert boss("GET", guide)["visible_seconds"] <= first["visible_seconds"] and views() == 2
    assert boss("POST", f"/devices/{made['id']}/new-password", 403)["code"] == "password_again"

    for ago in ("now() - interval '16 minutes'", "NULL"):
        typed(ago)
        answer = boss("GET", guide, 403)
        assert answer["code"] == "password_again" and first["password"] not in str(answer)
    assert views() == 2
    # Nothing else shows it either.
    for path in ("/devices", f"/devices/{made['id']}", f"/devices/{made['id']}/router-steps/server-down"):
        assert first["password"] not in str(boss("GET", path)), path

    assert boss("POST", "/auth/confirm-password", 403, password="no")["code"] == "wrong_password"
    boss("GET", guide, 403)
    confirm(boss)
    assert boss("GET", guide)["password"] == first["password"] and views() == 3

    # It counts for one session only: the same person in another browser is asked, too.
    other = Browser()
    other.sign_in(boss("GET", "/me")["email"])
    typed("NULL")
    confirm(boss)
    other("GET", guide, 403)
    boss("GET", guide)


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
