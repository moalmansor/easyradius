"""Plans, routers, brands, the wizard and search."""

import json
import re
from ipaddress import ip_address

import pytest
from conftest import PASSWORD, make_admin, rows

from easyradius.core import access, health
from easyradius.core.db import system_session
from easyradius.radius import brands

BRANDS, PROBLEMS = brands.read_all()


def router(one, expect=201, **more):
    return one(
        "POST", "/devices", expect, **({"brand": "mikrotik", "name": "Reception", "address": "192.168.1.1"} | more)
    )


# ---------------------------------------------------------------- brands
def test_our_brands_are_right():
    assert PROBLEMS == [] and len(BRANDS) == 17
    for key, brand in BRANDS.items():
        assert brand.definition.evidence or key in {"other", "ruijie"}, key


EXPECTED = {
    "mikrotik": [("Mikrotik-Rate-Limit", "2000k/10000k")],
    "unifi": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "omada": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "meraki": [("Maximum-Data-Rate-Upstream", "2000000"), ("Maximum-Data-Rate-Downstream", "10000000"), ("Filter-Id", "Staff")],
    "cisco": [("Airespace-Data-Bandwidth-Average-Contract", "10000"), ("Airespace-Data-Bandwidth-Average-Contract-Upstream", "2000")],
    "aruba_central": [("Aruba-User-Role", "Staff")],
    "aruba_instant_on": [],
    "ruckus": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "fortinet": [("Fortinet-Group-Name", "Staff")],
    "huawei": [("Huawei-Input-Average-Rate", "2000000"), ("Huawei-Output-Average-Rate", "10000000")],
    "ruijie": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "grandstream": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "cambium": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "pfsense": [("pfSense-Bandwidth-Max-Up", "2000000"), ("pfSense-Bandwidth-Max-Down", "10000000")],
    "pfsense/opnsense": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
    "openwrt": [],
    "coovachilli": [("ChilliSpot-Bandwidth-Max-Up", "2000"), ("ChilliSpot-Bandwidth-Max-Down", "10000")],
    "other": [("WISPr-Bandwidth-Max-Up", "2000000"), ("WISPr-Bandwidth-Max-Down", "10000000")],
}  # fmt: skip


def test_whatever_is_not_a_plain_yes_is_explained(boss, helper):
    for brand in boss("GET", "/brands"):
        for name, ability in brand["features"].items():
            assert ability["support"] == "yes" or ability["note"], (brand["key"], name)


def test_speed_limits_of_every_brand(boss, helper):
    """10 Mbps down and 2 Mbps up, as every brand wants to read it."""
    plan = boss("POST", "/plans", 201, name="Staff", down_kbps=10_000, up_kbps=2_000)["id"]
    found: dict[str, list] = {key: [] for key in EXPECTED}
    for profile, name, value in rows(
        "SELECT profile, attribute, value FROM app.plan_reply_items WHERE plan_id = :p ORDER BY profile, position",
        p=plan,
    ):
        found[profile].append((name, value))
    assert found == EXPECTED


def test_unlimited_sends_no_speed(boss, helper):
    boss("POST", "/plans", 201, name="Free")
    names = {r[0] for r in rows("SELECT DISTINCT attribute FROM app.plan_reply_items")}
    assert names == {"Filter-Id", "Aruba-User-Role", "Fortinet-Group-Name"}  # only names of groups
    boss("POST", "/plans", 201, name="Down", down_kbps=8_000)
    value = rows("SELECT value FROM app.plan_reply_items WHERE attribute = 'Mikrotik-Rate-Limit'")
    assert value == [(f"{brands.NO_LIMIT}k/8000k",)]


@pytest.mark.parametrize("item", [
    {"attribute": "Mikrotik-Group", "value": "full"}, {"attribute": "Service-Type", "value": "Administrative-User"},
    {"attribute": "Cisco-AVPair", "value": "shell:priv-lvl=15"}, {"attribute": "Cleartext-Password", "value": "x"},
    {"attribute": "Filter-Id", "value": "{__import__('os')}"}, {"attribute": "Filter-Id", "value": "{down_kbps.real}"},
    {"attribute": "Filter-Id", "value": "{2**99999999}"}, {"attribute": "Filter-Id", "value": "{unknown}"},
    {"attribute": "A b", "value": "x"},
])  # fmt: skip
def test_a_brand_cannot_give_rights_or_run_programs(item):
    with pytest.raises((ValueError, brands.BrandError)):
        brands.Item.model_validate(item)


def test_own_brand(boss, helper, server):
    """A folder is enough. A mistake in it leaves out only this brand."""
    import shutil

    from easyradius.core.config import config

    own = server / "brands"
    shutil.copytree(config().brands_dir / "other", own / "acme")
    text = (own / "acme/brand.yaml").read_text().replace("key: other", "key: acme")
    (own / "acme/brand.yaml").write_text(re.sub(r"(?m)^name: .*$", "name: Acme", text))
    shutil.copytree(own / "acme", own / "broken")
    try:
        with system_session() as db:
            problems = access.load_brands(db)
        assert len(problems) == 1 and "broken" in problems[0]
        found = {b["key"]: b for b in boss("GET", "/brands")}
        assert found["acme"]["own"] and found["acme"]["name"] == "Acme" and len(found) == 18
        router(boss, brand="acme")
    finally:
        shutil.rmtree(own)
    with system_session() as db:
        access.load_brands(db)
    assert rows("SELECT count(*) FROM app.brands WHERE key = 'acme'")[0][0] == 1  # still in use
    rows("DELETE FROM app.devices RETURNING 1")
    with system_session() as db:
        access.load_brands(db)
    assert rows("SELECT count(*) FROM app.brands")[0][0] == 17


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("key", sorted(BRANDS))
def test_guides(boss, helper, key, language):
    models = [m.key for m in BRANDS[key].definition.models] or [None]
    for model in models:
        made = router(boss, brand=key, model=model)
        guide = boss("GET", f"/devices/{made['id']}/guide?language={language}")
        password = guide["password"]
        assert len(password) == 24 and re.fullmatch(r"[a-z2-9]+", password) and not set(password) & set("01ilo")
        text = json.dumps(guide["sections"], ensure_ascii=False)
        assert "203.0.113.7" in text and password in text
        assert not re.search(r"{\w+}", text)
        assert guide["sections"][0]["key"] == "connect" and len(guide["sections"][0]["steps"]) >= 2
        down = boss("GET", f"/devices/{made['id']}/router-steps/server-down?language={language}")
        assert down["answer"] is None and down["section"]["steps"]
        boss("DELETE", f"/devices/{made['id']}")
    answer = boss.http.get(f"/api/v1/brands/{key}/logo")
    assert answer.headers["content-type"] == "image/svg+xml" and "<svg" in answer.text
    assert answer.headers["content-security-policy"].startswith("default-src 'none'")


# ---------------------------------------------------------------- routers
def test_router(boss, helper):
    made = router(boss)
    action, data = helper[-1]
    assert action == "devices_sync" and [d["address"] for d in data["devices"]] == ["192.168.1.1"]
    secret = data["devices"][0]["secret"]
    assert len(secret) == 24 and secret not in str(rows("SELECT * FROM app.devices"))
    assert made["status"] == "never" and made["features"]["speed_limit"]["support"] == "yes"
    assert router(boss, 409, name="Other")["fields"][0]["field"] == "address"
    assert router(boss, 409, address="192.168.1.2")["fields"][0]["field"] == "name"
    for address in ("127.0.0.1", "224.0.0.1", "0.0.0.0", "router.local", "300.1.1.1"):
        assert router(boss, 422, address=address, name="X")["fields"][0]["field"] == "address"
    assert router(boss, 422, address="8.8.8.8", name="Far")["code"] == "public_address"
    assert router(boss, address="8.8.8.8", name="Far", public_address_ok=True)["public_address"]
    boss("PATCH", f"/devices/{made['id']}", name="Front desk", address="10.1.1.1")
    assert {d["address"] for d in helper[-1][1]["devices"]} == {"10.1.1.1", "8.8.8.8"}
    boss("DELETE", f"/devices/{made['id']}")
    assert {d["address"] for d in helper[-1][1]["devices"]} == {"8.8.8.8"}
    assert boss("POST", f"/devices/{made['id']}/restore")["name"] == "Front desk"
    assert len(helper[-1][1]["devices"]) == 2
    boss("POST", "/auth/confirm-password", password=PASSWORD)
    boss("POST", f"/devices/{made['id']}/new-password")
    assert secret not in {d["secret"] for d in helper[-1][1]["devices"]}


def test_ipv6_router(boss, helper):
    assert router(boss, address="fd12:3456::1")["address"] == "fd12:3456::1"
    assert router(boss, name="Mapped", address="::ffff:10.0.0.9")["address"] == "10.0.0.9"


def test_access_points_with_one_password(boss, helper):
    first = router(boss, brand="unifi", address="10.0.0.1")
    router(boss, brand="unifi", address="10.0.0.2", name="Second", same_password_as=first["id"])
    assert len({d["secret"] for d in helper[-1][1]["devices"]}) == 1


def test_change_the_brand(boss, helper):
    made = router(boss)
    boss("PUT", f"/devices/{made['id']}/router-steps/server-down", answer="refuse")
    changed = boss("PATCH", f"/devices/{made['id']}", brand="pfsense", model="opnsense")
    assert changed["brand_name"] == "OPNsense" and changed["vpn_looks_like_login"]
    assert changed["when_server_down"] is None  # asked again: another router may behave differently
    assert rows("SELECT profile FROM app.devices")[0][0] == "pfsense/opnsense"
    boss("PATCH", f"/devices/{made['id']}", 404, brand="pfsense", model="nothing")


def test_older_routers(boss, helper):
    made = router(boss)
    assert boss("POST", f"/devices/{made['id']}/allow-older", 422, allow=True)["code"] == "confirm_older"
    assert boss("POST", f"/devices/{made['id']}/allow-older", allow=True, confirm=True)["allow_older"]
    assert helper[-1][1]["devices"][0]["older"] is True
    assert boss("GET", "/audit-log?action=device.older_allowed")["items"]


def test_check_device(boss, helper, monkeypatch):
    made = router(boss)
    since = "2027-01-01T00:00:00Z"
    path = f"/devices/{made['id']}/check?since={since}"
    assert boss("GET", path)["state"] == "waiting"
    rows("INSERT INTO app.unknown_devices (address) VALUES ('192.168.1.99') RETURNING 1")
    assert boss("GET", path)["reached_from_elsewhere"] == "192.168.1.99"
    rows("UPDATE app.devices SET last_problem = 'older_method', last_problem_at = now() RETURNING 1")
    assert boss("GET", path)["state"] == "older_method"
    rows("UPDATE app.devices SET last_problem = NULL, last_problem_at = NULL, last_seen_at = now() RETURNING 1")
    assert boss("GET", path)["state"] == "good"
    assert boss("GET", f"/devices/{made['id']}")["status"] == "online"


def test_unknown_router(boss, helper):
    rows("INSERT INTO app.unknown_devices (address, attempts) VALUES ('10.9.9.9', 3), ('10.9.9.8', 1) RETURNING 1")
    assert {u["address"] for u in boss("GET", "/unknown-devices")} == {"10.9.9.9", "10.9.9.8"}
    boss("POST", "/unknown-devices/10.9.9.8/dismiss")
    router(boss, address="10.9.9.9")
    assert boss("GET", "/unknown-devices") == []


def test_sites(boss, helper):
    first = boss("GET", "/sites")
    assert len(first) == 1
    boss("DELETE", f"/sites/{first[0]['id']}", 409)
    second = boss("POST", "/sites", 201, name="Branch")
    boss("POST", "/sites", 409, name="Branch")
    made = router(boss, site_id=second["id"])
    assert made["site"] == "Branch"
    boss("DELETE", f"/sites/{second['id']}", 409)
    boss("DELETE", f"/devices/{made['id']}")
    rows("DELETE FROM app.devices RETURNING 1")
    boss("DELETE", f"/sites/{second['id']}")


@pytest.mark.parametrize(
    ("address", "public"),
    [("10.0.0.1", False), ("192.168.1.1", False), ("8.8.8.8", True), ("fd00::1", False), ("2a00::1", True)],
)
def test_public_addresses(address, public):
    assert access.is_public(ip_address(address)) is public


# ---------------------------------------------------------------- plans
def test_plans(boss, helper):
    first = boss("POST", "/plans", 201, name="Staff", hours=[{"weekdays": [5, 1, 1], "start": "08:00", "end": "17:00"}])
    assert first["is_default"] and first["hours"][0]["weekdays"] == [1, 5]
    assert boss("POST", "/plans", 409, name="staff")["fields"][0]["field"] == "name"
    copied = boss("POST", f"/plans/{first['id']}/duplicate", 201, name="Staff 2")
    assert copied["hours"] == first["hours"] and not copied["is_default"]
    user = boss("POST", "/users", 201, username="sara", plan_id=copied["id"])["user"]
    assert boss("GET", f"/plans/{copied['id']}")["users"] == 1
    answer = boss("POST", f"/plans/{copied['id']}/remove", 409)
    assert answer["code"] == "plan_in_use"
    assert boss("POST", f"/plans/{first['id']}/remove", 409)["code"] == "default_plan"
    boss("POST", f"/plans/{copied['id']}/remove", move_to=first["id"])
    assert boss("GET", f"/users/{user['id']}")["plan"] == "Staff"
    boss("POST", "/plans", 201, name="Staff 2")  # the name is free again
    assert len(boss("GET", "/plans")) == 2
    boss("PATCH", f"/plans/{first['id']}", 422, down_kbps=-1)
    assert boss("PATCH", f"/plans/{first['id']}", hours=[])["hours"] == []


def test_templates(boss, helper):
    found = boss("GET", "/plans/templates")
    assert [t["key"] for t in found] == ["staff", "students", "guests", "management", "unlimited"]
    for t in found:
        boss("POST", "/plans", 201, name=t["key"], template_key=t.pop("key"), **t)


def test_what_the_routers_do_with_a_plan(boss, helper):
    plan = boss("POST", "/plans", 201, name="Staff")["id"]
    router(boss)
    router(boss, brand="openwrt", name="Small", address="10.0.0.5")
    found = {s["brand"]: s["support"] for s in boss("GET", f"/plans/{plan}/device-support")}
    assert found["mikrotik"] == "yes" and found["openwrt"] == "no"


# ---------------------------------------------------------------- first steps
def test_wizard_and_checklist(boss, helper, monkeypatch):
    state = boss("GET", "/setup/steps")
    assert state["next"] == "organization" and not state["finished"]
    boss("PUT", "/setup/steps/organization", status="done")
    assert boss("PUT", "/setup/steps/users", status="skipped")["next"] == "connections"
    assert {i["item"]: i["status"] for i in boss("GET", "/checklist")} == dict.fromkeys(
        ("device", "user", "test", "vouchers", "backups"), "open"
    )
    made = router(boss)
    fine = {k: ("ok", {}) for k in ("services", "logins", "database", "web_certificate")}
    monkeypatch.setattr(health, "run_all", lambda _db: fine)
    done = boss("POST", "/setup/finish")
    tests = {t["key"]: t for t in done["tests"]}
    assert done["ready"] and tests["routers"]["detail"]["silent"] == ["Reception"]
    assert tests["server_down"]["detail"]["unsaid"] == ["Reception"]
    assert boss("GET", "/setup/steps")["finished"]
    rows("UPDATE app.devices SET last_seen_at = now() RETURNING 1")
    boss("PUT", f"/devices/{made['id']}/router-steps/server-down", answer="refuse")
    tests = {t["key"]: t for t in boss("POST", "/setup/finish")["tests"]}
    assert tests["routers"]["status"] == tests["server_down"]["status"] == "ok"
    boss("PUT", "/checklist/backups", dismissed=True)
    found = {i["item"]: i["status"] for i in boss("GET", "/checklist")}
    assert found["device"] == "done" and found["backups"] == "dismissed" and found["user"] == "open"
    assert boss("POST", "/setup/restart")["next"] == "organization"
    monkeypatch.setattr(health, "run_all", lambda _db: fine | {"logins": ("problem", {})})
    assert not boss("POST", "/setup/finish")["ready"]


def test_search(boss, helper):
    boss("POST", "/plans", 201, name="Hartfield")
    boss("POST", "/users", 201, username="lina", full_name="Lina Hart")
    router(boss, name="Hart gate")
    found = boss("GET", "/search?q=hart")
    assert [(f["kind"], f["title"]) for f in found] == [
        ("user", "Lina Hart"), ("device", "Hart gate"), ("plan", "Hartfield"),
    ]  # fmt: skip
    assert boss("GET", "/search?q=192.168.1")[0]["kind"] == "device"
    assert boss("GET", "/search?q=%00") == []
    plan = boss("GET", "/plans")[0]["id"] if boss("GET", "/plans") else boss("POST", "/plans", 201, name="P")["id"]
    boss("POST", "/voucher-batches", 201, plan_id=plan, quantity=1)
    code = boss("GET", "/vouchers")["items"][0]["code"]  # as printed: ABCD-EFGH
    for typed in (code, code.lower(), code[:7]):
        assert [(f["kind"], f["title"]) for f in boss("GET", f"/search?q={typed}")] == [("voucher", code)]


def test_server_address_in_the_guides(boss, helper):
    assert boss("GET", "/settings/server") == {"address": None, "used": "203.0.113.7"}
    assert boss("PUT", "/settings/server", address="10.20.30.40")["used"] == "10.20.30.40"
    made = router(boss)
    assert boss("GET", f"/devices/{made['id']}/guide")["server_address"] == "10.20.30.40"
    boss("PUT", "/settings/server", 422, address="bad address")


def test_dashboard_and_alerts(boss, helper):
    tenant = rows("SELECT id FROM app.tenants")[0][0]
    rows(
        "INSERT INTO app.alerts (tenant_id, alert_key, severity) VALUES (:t, 'router_admin_login', 'warning') RETURNING 1",
        t=tenant,
    )
    assert boss("GET", "/dashboard") == {
        "users": 0,
        "online": 0,
        "failed_today": 0,
        "routers": 0,
        "routers_online": 0,
        "bytes_today": 0,
        "bytes_yesterday": 0,
        "hours": [],
        "top": [],
    }
    alert = boss("GET", "/alerts")[0]
    reader = make_admin(boss, "read@example.com", "read_only")
    reader("POST", f"/alerts/{alert['id']}/resolve", 403)
    boss("POST", f"/alerts/{alert['id']}/resolve")
    assert boss("GET", "/alerts") == []
