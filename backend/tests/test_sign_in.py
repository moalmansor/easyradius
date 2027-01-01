import time
from datetime import timedelta

import pytest
from conftest import PASSWORD, Browser, make_admin, rows

from easyradius.core import ratelimit, system, totp
from easyradius.core.db import system_session


def new_code() -> str:
    with system_session() as db:
        return system.new_setup_code(db)


def test_first_admin_needs_the_code(browser):
    new_code()
    assert browser("GET", "/setup") == {"needed": True}
    data = {"name": "Mona", "email": "mona@example.com", "password": PASSWORD}
    for wrong in ("aaaa-bbbb-cccc", "x"):
        assert browser("POST", "/setup/claim", 403, setup_code=wrong, **data)["code"] == "wrong_setup_code"
    code = new_code()
    browser("POST", "/setup/claim", setup_code=code.upper().replace("-", " "), **data)
    assert browser("GET", "/setup") == {"needed": False}
    assert browser("GET", "/me")["role"] == "super_admin"
    assert Browser()("POST", "/setup/claim", 409, setup_code=code, **data)["code"] == "already_set_up"


def test_setup_code_cannot_be_guessed(browser):
    code = new_code()
    data = {"name": "Eve", "email": "eve@example.com", "password": PASSWORD}
    for _ in range(10):
        browser("POST", "/setup/claim", 403, setup_code="aaaa-aaaa-aaaa", **data)
    browser("POST", "/setup/claim", 403, setup_code=code, **data)  # too late, even with the right one
    browser("POST", "/setup/claim", setup_code=new_code(), **data)


def test_no_setup_without_a_code(browser):
    answer = browser("POST", "/setup/claim", 403, setup_code="none", name="a", email="a@example.com", password=PASSWORD)
    assert answer["code"] == "wrong_setup_code"


@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("short", "password_too_short"),
        ("password1234", "password_too_common"),
        ("aaaaaaaaaaaaaa", "password_too_common"),
        ("monaexample1", "password_personal"),
    ],
)
def test_weak_passwords(browser, password, code):
    data = {"name": "Monaexample", "email": "m@example.com", "password": password}
    answer = browser("POST", "/setup/claim", 422, setup_code=new_code(), **data)
    assert answer["code"] == code
    assert answer["fields"][0]["field"] == "password"


def test_same_answer_for_unknown_and_known_accounts(boss):
    known, unknown = Browser("198.51.100.1"), Browser("198.51.100.2")
    for _ in range(5):
        a = known.sign_in("mona@example.com", "wrong", 401)
        b = unknown.sign_in("nobody@example.com", "wrong", 401)
        assert {k: v for k, v in a.items() if k != "request_id"} == {k: v for k, v in b.items() if k != "request_id"}
    assert known.sign_in("mona@example.com", PASSWORD, 429)["code"] == "too_many_attempts"
    assert unknown.sign_in("nobody@example.com", "x", 429)["code"] == "too_many_attempts"


def test_waiting_ends_by_itself(boss):
    assert [ratelimit.wait_after(n) for n in (4, 5, 6, 8, 50)] == [timedelta(minutes=m) for m in (0, 1, 2, 8, 15)]
    one = Browser()
    for _ in range(5):
        one.sign_in("mona@example.com", "wrong", 401)
    rows("UPDATE app.admins SET locked_until = now() - interval '1 second' RETURNING 1")
    one.sign_in("mona@example.com")


def test_one_address_cannot_try_many_accounts(boss):
    eve = Browser("198.51.100.66")
    for n in range(30):
        eve.sign_in(f"user{n}@example.com", "x", 401)
    eve.sign_in("another@example.com", "x", 429)
    Browser("198.51.100.67").sign_in("mona@example.com")


def test_cookie_is_protected(boss):
    answer = Browser().http.post("/api/v1/auth/login", json={"email": "mona@example.com", "password": PASSWORD})
    cookie = answer.headers["set-cookie"].lower()
    for part in ("__host-er_session=", "secure", "httponly", "samesite=lax", "path=/"):
        assert part in cookie
    assert "domain=" not in cookie
    stored = rows("SELECT token_hash FROM app.admin_sessions")
    assert all(len(r[0]) == 32 for r in stored)


def test_changes_need_the_csrf_value(boss):
    good = boss.http.headers.pop("x-csrf-token")
    assert boss("PATCH", "/me", 403, theme="dark")["code"] == "csrf"
    boss.http.headers["x-csrf-token"] = "0" * 64
    boss("PATCH", "/me", 403, theme="dark")
    boss.http.headers["x-csrf-token"] = good
    assert boss("PATCH", "/me", theme="dark")["theme"] == "dark"


@pytest.mark.parametrize("change", ["last_seen_at = now() - interval '31 minutes'", "expires_at = now()"])
def test_session_ends(boss, change):
    boss("GET", "/me")
    rows(f"UPDATE app.admin_sessions SET {change} RETURNING 1")
    boss("GET", "/me", 401)


def test_background_requests_do_not_keep_the_session_alive(boss):
    rows("UPDATE app.admin_sessions SET last_seen_at = now() - interval '20 minutes' RETURNING 1")
    boss.http.get("/api/v1/health", headers={"x-background": "1"})
    assert rows("SELECT now() - last_seen_at > interval '19 minutes' FROM app.admin_sessions")[0][0]
    boss("GET", "/me")
    assert not rows("SELECT now() - last_seen_at > interval '19 minutes' FROM app.admin_sessions")[0][0]


def test_sign_out(boss):
    boss("POST", "/auth/logout")
    boss("GET", "/me", 401)
    assert rows("SELECT count(*) FROM app.admin_sessions")[0][0] == 0


def turn_on(one: Browser) -> tuple[bytes, list[str]]:
    import base64

    one("POST", "/auth/confirm-password", password=PASSWORD)
    secret = base64.b32decode(one("POST", "/me/two-factor/start")["secret"])
    left = 30 - time.time() % 30
    if left < 8:  # a new code would start in the middle of a test
        time.sleep(left)
    step = totp.matching_step(secret, totp.code_at(secret, int(time.time() // 30)), None)
    codes = one("POST", "/me/two-factor", code=totp.code_at(secret, step))["recovery_codes"]
    return secret, codes


def test_two_factor(boss):
    secret, recovery = turn_on(boss)
    assert boss("GET", "/me")["two_factor"] is True
    one = Browser()
    assert one.sign_in("mona@example.com") == {"second_factor_needed": True, "csrf": None}
    one("GET", "/me", 401)  # half signed in is not signed in
    used = totp.code_at(secret, int(time.time() // 30))
    assert one("POST", "/auth/second-factor", 401, code=used)["code"] == "wrong_code"  # a code works once
    following = totp.code_at(secret, int(time.time() // 30) + 1)
    one("POST", "/auth/second-factor", code=following)
    one("GET", "/me")
    two = Browser()
    two.sign_in("mona@example.com")
    two("POST", "/auth/second-factor", recovery_code=recovery[0].upper())
    three = Browser()
    three.sign_in("mona@example.com")
    three("POST", "/auth/second-factor", 401, recovery_code=recovery[0])
    assert rows("SELECT totp_secret_enc FROM app.admins")[0][0].find(secret) == -1


def test_codes_cannot_be_guessed(boss):
    turn_on(boss)
    one = Browser()
    one.sign_in("mona@example.com")
    answers = [one("POST", "/auth/second-factor", 401, code="000000")["code"] for _ in range(5)]
    assert answers == ["wrong_code"] * 5
    one("POST", "/auth/second-factor", 429, code="000000")


def test_second_step_cookie_cannot_be_forged(browser):
    browser.http.cookies.set("__Host-er_second_step", "AAAA", domain="203.0.113.7")
    assert browser("POST", "/auth/second-factor", 401, code="123456")["code"] == "second_step_expired"


def test_two_factor_for_everyone(boss):
    everyone = {"require_two_factor": True, "idle_minutes": 30, "total_hours": 12}
    assert boss("PATCH", "/settings/security", 422, **everyone)["code"] == "two_factor_yourself_first"
    helper = make_admin_with_password(boss)
    turn_on(boss)
    boss("PATCH", "/settings/security", **everyone)
    assert helper("GET", "/me")["must_set_two_factor"] is True
    assert helper("GET", "/health", 403)["code"] == "two_factor_first"
    turn_on(helper)
    helper("GET", "/health")
    assert helper("DELETE", "/me/two-factor", 422)["code"] == "two_factor_required"


def make_admin_with_password(boss: Browser) -> Browser:
    boss("POST", "/auth/confirm-password", password=PASSWORD)
    return make_admin(boss, "help@example.com", "helpdesk")


def test_forgotten_password(boss):
    one = Browser()
    assert one("POST", "/auth/forgot-password", email="nobody@example.com") == {"ok": True}
    assert rows("SELECT count(*) FROM app.messages")[0][0] == 0
    assert one("POST", "/auth/forgot-password", email="MONA@example.com") == {"ok": True}
    event, recipient = rows("SELECT event, recipient FROM app.messages")[0]
    assert (event, recipient) == ("reset", "mona@example.com")
    waiting = str(rows("SELECT args FROM jobs.procrastinate_jobs")[0][0])
    assert "reset-password" not in waiting  # the link waits encrypted


def test_reset_link_works_once_and_signs_out(boss):
    from easyradius.api import auth
    from easyradius.core.models import Admin

    with system_session() as db:
        token = auth.new_link(db, db.query(Admin).one(), "admin_password_reset", timedelta(minutes=5))
    one = Browser()
    assert one("POST", "/auth/check-link", token=token)["email"] == "mona@example.com"
    one("POST", "/auth/reset-password", 422, token=token, password="short")
    one("POST", "/auth/reset-password", token=token, password="green-table-cloud-17")
    assert one("POST", "/auth/reset-password", 422, token=token, password=PASSWORD)["code"] == "link_expired"
    boss("GET", "/me", 401)
    one.sign_in("mona@example.com", PASSWORD, 401)
    one.sign_in("mona@example.com", "green-table-cloud-17")


def test_change_password_signs_out_other_devices(boss):
    other = Browser()
    other.sign_in("mona@example.com")
    boss("POST", "/me/password", 403, current_password="no", password="green-table-cloud-17")
    boss("POST", "/me/password", current_password=PASSWORD, password="green-table-cloud-17")
    boss("GET", "/me")
    other("GET", "/me", 401)


def test_sessions_list(boss):
    other = Browser("2001:db8::5")
    other.sign_in("mona@example.com")
    found = boss("GET", "/me/sessions")
    assert sorted(s["ip"] for s in found) == ["198.51.100.20", "2001:db8::5"]
    target = next(s["id"] for s in found if not s["this_one"])
    boss("DELETE", f"/me/sessions/{target}")
    other("GET", "/me", 401)
