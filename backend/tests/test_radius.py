"""Real requests to a real FreeRADIUS that uses our configuration and the database of these tests.

Every 127.0.0.x address plays a router of its own, except 127.0.0.1, which is the server itself."""

import grp
import os
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import STATE, Browser, rows
from sqlalchemy import text

from agent import probe
from agent.actions import Actions
from easyradius.radius.fr3.client import sign_in
from easyradius.radius.fr3.server import machine_has_ipv6

IMAGE = "freeradius/freeradius-server:3.2.11"
SECRET = "a-shared-password-1"
LOGIN_KEY, SELF_SECRET, SELF_PASSWORD = "ab" * 32, "cd" * 16, "ef" * 24
PHONE = "AA-BB-CC-00-00-01"
MIKROTIK = 14988


class NoControl:
    def wrong_passwords(self) -> dict[str, str]:
        return {}


def _agent() -> Actions:
    group = grp.getgrgid(os.getgid()).gr_name
    return Actions(STATE, NoControl(), group=group, web_group=group, proxy="", api="")  # type: ignore[arg-type]


def _known_secrets() -> None:
    from easyradius.core import system
    from easyradius.core.db import system_session

    with system_session() as db:
        system.secret(db, "radius.login_key", LOGIN_KEY)
        system.secret(db, "radius.system_secret", SELF_SECRET)
        system.secret(db, "radius.system_password", SELF_PASSWORD)
        system.radius_login(db)


def log_of(name: str) -> str:
    shown = subprocess.run(["docker", "logs", name], capture_output=True, text=True, check=False)
    return shown.stdout + shown.stderr


@pytest.fixture(scope="module")
def radius(server: Path) -> Iterator[str]:
    from easyradius.core import configure
    from easyradius.core.db import system_session
    from easyradius.radius.interface import radius_server

    _known_secrets()
    os.environ.pop("ER_IPV6", None)  # whatever this machine really has
    with system_session() as db:
        files = radius_server().build_config(configure.options(db))
    agent = _agent()
    agent._device_folders()
    agent._build(agent.radius / "1", files)
    (STATE / "reports").mkdir(exist_ok=True)
    name = f"er-test-radius-{os.getpid()}"
    subprocess.run(
        [
            *(
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "--network",
                os.environ.get("ER_TEST_NETWORK", "host"),
                "-v",
                f"{STATE}:{STATE}:ro",
                "-v",
                f"{STATE}/reports:/var/log/freeradius/radacct",
                IMAGE,
                "freeradius",
            ),
            *(["-X"] if os.environ.get("ER_RADIUS_DEBUG") else ["-f", "-l", "stdout"]),
            *("-d", str(agent.radius / "1")),
        ],
        check=True,
        capture_output=True,
    )
    try:
        for _ in range(50):
            if probe.alive(probe.Target("127.0.0.1", SELF_SECRET), timeout=0.3):
                break
            time.sleep(0.2)
        else:
            pytest.fail(log_of(name)[-3000:])
        yield name
    finally:
        if path := os.environ.get("ER_RADIUS_DEBUG"):
            Path(path).write_text(log_of(name))
        # FreeRADIUS's files belong to its own user, so only the container can delete them.
        empty = ["docker", "exec", "-u", "0", name, "find", "/var/log/freeradius/radacct", "-mindepth", "1", "-delete"]
        subprocess.run(empty, check=False, capture_output=True)
        subprocess.run(["docker", "rm", "-f", name], check=True, capture_output=True)


class World:
    """One organization with a plan, people and routers, written directly into the database."""

    def __init__(self, log: str) -> None:
        self.log = log
        self.tenant = rows("SELECT id FROM app.tenants WHERE slug = 'main'")[0][0]
        self.site = rows("SELECT id FROM app.sites WHERE tenant_id = :t", t=self.tenant)[0][0]
        self.routers: list[dict[str, object]] = []
        self.plan = self.new_plan("Staff")
        self.router = self.new_router("127.0.0.2")

    def run(self, sql: str, **values: object) -> None:
        from easyradius.core.db import system_session

        with system_session() as db:
            db.execute(text(sql), values)

    def new_plan(self, name: str, **columns: object) -> uuid.UUID:
        made = uuid.uuid4()
        keys = ", ".join(("id", "tenant_id", "name", "priority", *columns))
        marks = ", ".join((":id", ":t", ":n", "(SELECT count(*) + 1 FROM app.plans)", *(f":{k}" for k in columns)))
        self.run(f"INSERT INTO app.plans ({keys}) VALUES ({marks})", id=made, t=self.tenant, n=name, **columns)
        return made

    def sync(self) -> None:
        _agent().devices_sync({"devices": self.routers})

    def new_router(self, address: str, *, older: bool = False, brand: str = "mikrotik", sync: bool = True) -> str:
        made = str(uuid.uuid5(uuid.NAMESPACE_DNS, address))  # FreeRADIUS remembers it for some seconds
        self.run(
            "INSERT INTO app.devices (id, tenant_id, site_id, brand_key, profile, name, address, secret_enc)"
            " VALUES (:id, :t, :s, :b, :b, :n, :a, '')",
            id=made, t=self.tenant, s=self.site, b=brand, n=made, a=address,
        )  # fmt: skip
        self.routers.append({"id": made, "address": address, "secret": SECRET, "older": older})
        if sync:
            self.sync()
        return made

    def person(self, name: str, password: str, form: str = "nt", **columns: object) -> uuid.UUID:
        from easyradius.core import logins
        from easyradius.radius.interface import radius_server

        made = uuid.uuid4()
        values = {"plan_id": self.plan, **columns}
        keys = ", ".join(("id", "tenant_id", "username", *values))
        marks = ", ".join((":id", ":t", ":u", *(f":{k}" for k in values)))
        self.run(f"INSERT INTO app.users ({keys}) VALUES ({marks})", id=made, t=self.tenant, u=name, **values)
        key = bytes.fromhex(LOGIN_KEY)
        column, value = {
            "nt": ("nt_hash_enc", logins.seal(logins.nt_hash(password), made, key)),
            "pbkdf2": ("pbkdf2_sha256", radius_server().password_hash(password)),
            "vpn": ("generated_secret_enc", logins.seal(password.encode(), made, key)),
        }[form]
        self.run(f"INSERT INTO app.user_credentials (user_id, {column}) VALUES (:u, :v)", u=made, v=value)
        return made

    def voucher(self, code: str, **batch: object) -> uuid.UUID:
        made, group = uuid.uuid4(), uuid.uuid4()
        values = {"plan_id": self.plan, **batch}
        keys = ", ".join(("id", "tenant_id", "name", "quantity", *values))
        marks = ", ".join((":id", ":t", "'x'", "1", *(f":{k}" for k in values)))
        self.run(f"INSERT INTO app.voucher_batches ({keys}) VALUES ({marks})", id=group, t=self.tenant, **values)
        self.run(
            "INSERT INTO app.users (id, tenant_id, kind, username, plan_id) VALUES (:id, :t, 'voucher', :u, :p)",
            id=made, t=self.tenant, u=code, p=values["plan_id"],
        )  # fmt: skip
        self.run("INSERT INTO app.vouchers (user_id, batch_id, serial) VALUES (:u, :b, 1)", u=made, b=group)
        return made

    def login(
        self, name: str, password: str, method: str = "pap", *, source: str = "127.0.0.2", mac: str | None = PHONE,
        service: int | None = None, secret: str = SECRET, **options: object,
    ) -> probe.Answer | None:  # fmt: skip
        extra = ((31, mac.encode()),) if mac else ()
        if service:
            extra += ((6, service.to_bytes(4)),)
        target = probe.Target("127.0.0.1", secret)
        return sign_in(target, name, password, method, extra, source=source, timeout=3.0, **options)  # type: ignore[arg-type]

    def reason(self) -> str:
        return rows("SELECT reason_code FROM radius.login_events ORDER BY id DESC LIMIT 1")[0][0]

    def account(self, kind: int, session: str, mac: str = PHONE, name: str = "sara", *extra: tuple[int, bytes]) -> int:
        answer = probe.exchange(
            probe.Target("127.0.0.1", SECRET, 1813),
            probe.ACCOUNTING_REQUEST,
            ((40, kind.to_bytes(4)), (44, session.encode()), (1, name.encode()), (31, mac.encode()), *extra),
            source="127.0.0.2",
            sealed=False,
        )
        return answer.code if answer else 0


@pytest.fixture
def world(radius: str) -> Iterator[World]:
    _known_secrets()
    made = World(radius)
    yield made
    made.routers = []
    made.sync()
    with_all = "app.devices, app.plans, app.users, app.unknown_devices, app.alerts, radius.radacct"
    import psycopg

    from easyradius.core.config import config

    with psycopg.connect(config().owner_database_url.replace("+psycopg", "")) as db:
        db.execute(f"TRUNCATE {with_all}, radius.login_events CASCADE")
    time.sleep(1.1)  # FreeRADIUS lets one new address per second in


def accepted(answer: probe.Answer | None) -> bool:
    return answer is not None and answer.code == probe.ACCESS_ACCEPT


def refused(answer: probe.Answer | None) -> bool:
    return answer is not None and answer.code == probe.ACCESS_REJECT


def test_passwords_and_methods(world: World) -> None:
    world.person("sara", "correct horse 1")
    world.person("omar", "correct horse 2", "pbkdf2")
    world.person("vpn", "k7mk4rtdx2pq", "vpn")
    table = {
        ("sara", "correct horse 1"): {"pap": True, "mschap": True, "chap": False},
        ("omar", "correct horse 2"): {"pap": True, "mschap": False, "chap": False},
        ("vpn", "k7mk4rtdx2pq"): {"pap": True, "mschap": True, "chap": True},
    }
    for (name, password), methods in table.items():
        for method, works in methods.items():
            answer = world.login(name, password, method)
            assert accepted(answer) is works, (name, method, world.reason())
            assert world.reason() == ("ok" if works else "method_not_supported")
    for method in ("pap", "mschap"):
        assert refused(world.login("sara", "wrong", method))
        assert world.reason() == "wrong_password"
    assert refused(world.login("vpn", "wrong", "chap"))
    assert world.reason() == "wrong_password"
    assert accepted(world.login("SARA", "correct horse 1"))
    assert refused(world.login("nobody", "x"))
    assert world.reason() == "unknown_user"
    found = rows("SELECT username, mac, method, accepted, source FROM radius.login_events ORDER BY id LIMIT 1")
    assert [tuple(r) for r in found] == [("sara", "aa:bb:cc:00:00:01", "pap", True, "radius")]


def test_vouchers(world: World) -> None:
    hour = world.voucher("k7m4rtdx", valid_for_seconds=3600)
    assert accepted(world.login("K7M4-RTDX", "k7m4 rtdx"))
    for method in ("chap", "mschap"):
        assert accepted(world.login("K7m4-Rtdx", "K7m4-Rtdx", method)), world.reason()
    ends, first = rows("SELECT expires_at - first_login_at, first_login_at FROM app.users WHERE id = :u", u=hour)[0]
    assert ends.total_seconds() == 3600
    answer = world.login("k7m4rtdx", "k7m4rtdx")
    assert answer and 3500 < int.from_bytes(dict(answer.attributes)[27]) <= 3600
    assert rows("SELECT first_login_at FROM app.users WHERE id = :u", u=hour)[0][0] == first
    assert refused(world.login("k7m4rtdx", "other"))
    assert world.reason() == "wrong_password"
    world.run("UPDATE app.users SET expires_at = now() WHERE id = :u", u=hour)
    assert refused(world.login("k7m4rtdx", "k7m4rtdx"))
    assert world.reason() == "voucher_expired"
    world.run("UPDATE app.vouchers SET cancelled_at = now() WHERE user_id = :u", u=hour)
    assert refused(world.login("k7m4rtdx", "k7m4rtdx"))
    assert world.reason() == "voucher_cancelled"
    world.voucher("aaaabbbb", use_before="2026-01-01")
    assert refused(world.login("aaaabbbb", "aaaabbbb"))
    assert world.reason() == "voucher_expired"


def test_one_code_for_many_people(world: World) -> None:
    code = world.voucher("conf2027", people_per_code=2, valid_for_seconds=3600)
    assert accepted(world.login("conf2027", "conf2027", mac="AA-BB-CC-00-00-01"))
    assert accepted(world.login("conf2027", "conf2027", mac="AA-BB-CC-00-00-02"))
    assert refused(world.login("conf2027", "conf2027", mac="AA-BB-CC-00-00-03"))
    assert world.reason() == "code_full"
    assert refused(world.login("conf2027", "conf2027", mac=None))
    assert world.reason() == "device_address_missing"
    # Each person has an own end: the first hour is over for one phone only.
    world.run("UPDATE app.client_devices SET expires_at = now() WHERE mac = 'aa:bb:cc:00:00:01'")
    assert refused(world.login("conf2027", "conf2027", mac="AA-BB-CC-00-00-01"))
    assert world.reason() == "voucher_expired"
    assert accepted(world.login("conf2027", "conf2027", mac="aabb.cc00.0002"))
    assert rows("SELECT expires_at FROM app.users WHERE id = :u", u=code)[0][0] is None


def test_end_pause_and_hours(world: World) -> None:
    sara = world.person("sara", "pw-of-sara")
    table = {
        "status = 'disabled'": "disabled",
        "status = 'paused'": "paused",
        "status = 'paused', paused_until = now() + interval '1 day'": "paused",
        "status = 'active', paused_until = NULL, expires_at = now()": "expired",
        "deleted_at = now(), expires_at = NULL": "unknown_user",
    }
    for change, reason in table.items():
        world.run(f"UPDATE app.users SET {change} WHERE id = :u", u=sara)
        assert refused(world.login("sara", "pw-of-sara"))
        assert world.reason() == reason
    world.run("UPDATE app.users SET deleted_at = NULL, status = 'paused', paused_until = now()")
    assert accepted(world.login("sara", "pw-of-sara"))
    # Hours around now, in the time zone of the organization, and the router is told when they end.
    world.run("UPDATE app.tenants SET time_zone = 'Asia/Baghdad'")
    now = "now() AT TIME ZONE 'Asia/Baghdad'"
    add = "INSERT INTO app.plan_hours (plan_id, weekdays, start_time, end_time) SELECT :p, '{1,2,3,4,5,6,7}', "
    world.run(add + f"({now} - interval '1 hour')::time, ({now} + interval '30 minutes')::time", p=world.plan)
    answer = world.login("sara", "pw-of-sara")
    assert accepted(answer)
    assert answer and 1700 < int.from_bytes(dict(answer.attributes)[27]) <= 1800
    world.run("DELETE FROM app.plan_hours")
    world.run(add + f"({now} + interval '1 hour')::time, ({now} + interval '2 hours')::time", p=world.plan)
    assert refused(world.login("sara", "pw-of-sara"))
    assert world.reason() == "outside_hours"


def test_validity_from_the_first_login(world: World) -> None:
    plan = world.new_plan("Week", valid_for_seconds=604800)
    world.person("omar", "pw-of-omar", plan_id=plan)
    assert accepted(world.login("omar", "pw-of-omar"))
    assert rows("SELECT expires_at - first_login_at FROM app.users")[0][0].days == 7


def test_devices_at_once(world: World) -> None:
    plan = world.new_plan("Two", max_devices=2)
    sara = world.person("sara", "pw-of-sara", plan_id=plan)
    first, second, third = (f"AA-BB-CC-00-00-0{i}" for i in (1, 2, 3))
    for mac in (first, second):
        assert accepted(world.login("sara", "pw-of-sara", mac=mac))
    assert refused(world.login("sara", "pw-of-sara", mac=third))  # before any report of the router
    assert world.reason() == "too_many_devices"
    assert accepted(world.login("sara", "pw-of-sara", mac=first))  # the same phone again
    assert world.account(1, "s1", first) == world.account(1, "s2", second) == 5
    assert refused(world.login("sara", "pw-of-sara", mac=third))
    assert world.account(2, "s2", second) == 5
    assert accepted(world.login("sara", "pw-of-sara", mac=third))
    # A router that lost its power never says that the first one left.
    world.run("DELETE FROM app.user_overrides")
    import psycopg

    from easyradius.core.config import config

    with psycopg.connect(config().owner_database_url.replace("+psycopg", "")) as db:
        db.execute("UPDATE radius.login_events SET at = at - interval '1 minute'")
        db.execute(
            "UPDATE radius.radacct SET acctupdatetime = now() - interval '17 minutes' WHERE acctstoptime IS NULL"
        )
    assert accepted(world.login("sara", "pw-of-sara", mac=second))
    world.run("INSERT INTO app.user_overrides (user_id, unlimited) VALUES (:u, '{devices}')", u=sara)
    assert accepted(world.login("sara", "pw-of-sara", mac="AA-BB-CC-00-00-09"))


def test_connections_are_recorded(world: World) -> None:
    sara = world.person("sara", "pw-of-sara")
    answer = world.login("sara", "pw-of-sara")
    assert answer
    kind, big = (25, dict(answer.attributes)[25]), ((42, (5).to_bytes(4)), (52, (1).to_bytes(4)), (43, (7).to_bytes(4)))
    assert world.account(1, "one", PHONE, "another name", kind) == 5
    assert (
        world.account(3, "one", PHONE, "another name", kind, (46, (60).to_bytes(4)), (8, bytes([10, 0, 0, 9])), *big)
        == 5
    )
    found = rows(
        "SELECT user_id, callingstationid, acctinputoctets, acctoutputoctets, acctsessiontime,"
        " host(framedipaddress), acctstoptime FROM radius.radacct"
    )
    assert [tuple(r) for r in found] == [(sara, "aa:bb:cc:00:00:01", 2**32 + 5, 7, 60, "10.0.0.9", None)]
    assert world.account(7, "restart") == 5  # the router starts again
    assert rows("SELECT acctterminatecause FROM radius.radacct WHERE acctstoptime IS NOT NULL")[0][0] == "NAS-Reboot"


def test_router_admin_pages_stay_closed(world: World) -> None:
    world.person("sara", "pw-of-sara")
    for service, mac in ((6, PHONE), (7, None), (1, None)):
        assert refused(world.login("sara", "pw-of-sara", service=service, mac=mac))
        assert world.reason() == "router_admin_login"
    assert rows("SELECT alert_key, detail->>'username' FROM app.alerts")[0] == ("router_admin_login", "sara")
    assert accepted(world.login("sara", "pw-of-sara", service=1, mac=PHONE))  # a hotspot
    assert accepted(world.login("sara", "pw-of-sara", service=2, mac=None))  # a VPN


def test_add_change_and_remove_a_router_without_restart(world: World) -> None:
    world.person("sara", "pw-of-sara")
    new = "127.0.0.3"
    assert world.login("sara", "pw-of-sara", source=new) is None
    assert rows("SELECT host(address), attempts FROM app.unknown_devices") == [(new, 1)]
    made = world.new_router(new)
    time.sleep(1.1)
    assert accepted(world.login("sara", "pw-of-sara", source=new))
    assert rows("SELECT last_seen_at IS NOT NULL FROM app.devices WHERE id = :d", d=made)[0][0]
    world.routers[-1]["secret"] = "another-password-2"
    world.sync()
    time.sleep(6)
    assert world.login("sara", "pw-of-sara", source=new) is None
    from agent.services import wrong_passwords

    assert list(wrong_passwords(log_of(world.log).splitlines())) == [made]
    assert accepted(world.login("sara", "pw-of-sara", source=new, secret="another-password-2"))
    world.routers.pop()
    world.sync()
    time.sleep(6)
    assert world.login("sara", "pw-of-sara", source=new, secret="another-password-2") is None


@pytest.mark.skipif(
    not machine_has_ipv6() and not os.environ.get("CI"), reason="this computer has no IPv6; GitHub's machines have it"
)
def test_a_router_with_an_ipv6_address(world: World) -> None:
    world.person("sara", "pw-of-sara")
    here = probe.Target("::1", SECRET)
    assert sign_in(here, "sara", "pw-of-sara", "pap", (), timeout=2.0) is None
    assert rows("SELECT host(address) FROM app.unknown_devices") == [("::1",)]
    world.new_router("::1")
    time.sleep(1.1)
    answer = sign_in(here, "sara", "pw-of-sara", "pap", (), timeout=3.0)
    assert accepted(answer), log_of(world.log)[-2000:]
    assert refused(sign_in(here, "sara", "wrong", "pap", (), timeout=3.0))


def test_older_devices_only_when_allowed(world: World) -> None:
    world.person("sara", "pw-of-sara")
    assert world.login("sara", "pw-of-sara", sealed=False) is None
    assert rows("SELECT last_problem FROM app.devices")[0][0] == "older_method"
    world.new_router("127.0.0.4", older=True)
    time.sleep(1.1)
    assert accepted(world.login("sara", "pw-of-sara", source="127.0.0.4", sealed=False))
    assert accepted(world.login("sara", "pw-of-sara"))  # the other way still works for the first one
    assert rows("SELECT last_problem FROM app.devices WHERE host(address) = '127.0.0.2'")[0][0] is None


def test_a_test_changes_nothing(world: World) -> None:
    world.voucher("k7m4rtdx", valid_for_seconds=3600)
    world.person("sara", "pw-of-sara")
    name = (32, f"easyradius-test:{world.tenant}:{world.router}".encode())
    target = probe.Target("127.0.0.1", SELF_SECRET)
    assert accepted(sign_in(target, "k7m4rtdx", "k7m4rtdx", extra=(name,)))
    answer = sign_in(target, "sara", "wrong", extra=(name,))
    assert answer and answer.text(18) == "wrong_password"
    assert rows("SELECT count(*) FROM app.users WHERE first_login_at IS NOT NULL")[0][0] == 0
    assert rows("SELECT DISTINCT source FROM radius.login_events") == [("test",)]
    # Without the name of a router, the account of the server is the only one that works here.
    assert refused(sign_in(target, "sara", "pw-of-sara"))
    # A router cannot pretend to be a test, and never learns the reason.
    answer = world.login("sara", "wrong")
    assert answer and answer.text(18) is None


def test_a_broken_database_is_silence_and_not_a_refusal(world: World) -> None:
    """The router asks again, or asks its second server; people are not told that their password is wrong."""
    import psycopg

    from easyradius.core.config import config

    world.person("sara", "pw-of-sara")
    broken = {
        "precheck": "text, text, text, text, text, text",
        "authorize": "text, text, text, text, text",
        "account": "text, inet, text, text, text, text, text, text, text, text, text, bigint, bigint, bigint, text, bigint",
    }
    for name, kinds in broken.items():
        with psycopg.connect(config().owner_database_url.replace("+psycopg", ""), autocommit=True) as db:
            db.execute(f"ALTER FUNCTION radius.{name}({kinds}) RENAME TO away")
            try:
                if name == "account":  # kept on the disk, and saved when the database is back
                    assert world.account(1, "one") == 5
                else:
                    assert world.login("sara", "pw-of-sara") is None
            finally:
                db.execute(f"ALTER FUNCTION radius.away({kinds}) RENAME TO {name}")
    assert accepted(world.login("sara", "pw-of-sara"))


def test_strange_names(world: World) -> None:
    for name in ("x' OR '1'='1", "a=27b", "سارة", "%{sql:SELECT 1}", "a\\b", "a b"):
        world.person(name, "pw-of-all")
        assert accepted(world.login(name, "pw-of-all")), (name, world.reason())
        assert rows("SELECT username FROM radius.login_events ORDER BY id DESC LIMIT 1")[0][0] == name


# Number of the vendor, number of the value, and the value itself, as the routers of each brand read them.
def _number(vendor: int, kind: int, value: int) -> tuple[int, int, bytes]:
    return vendor, kind, value.to_bytes(4)


_WISPR = {_number(14122, 7, 2_000_000), _number(14122, 8, 10_000_000)}
ON_THE_WIRE = {
    "mikrotik": {(14988, 8, b"2000k/10000k")},
    "cisco": {_number(14179, 7, 10_000), _number(14179, 13, 2_000)},
    "meraki": {_number(3561, 135, 2_000_000), _number(3561, 136, 10_000_000), (0, 11, b"Staff")},
    "aruba_central": {(14823, 1, b"Staff")},
    "aruba_instant_on": set(),
    "fortinet": {(12356, 1, b"Staff")},
    "huawei": {_number(2011, 2, 2_000_000), _number(2011, 5, 10_000_000)},
    "pfsense": {_number(13644, 1, 2_000_000), _number(13644, 2, 10_000_000)},
    "openwrt": set(),
    "coovachilli": {_number(14559, 4, 2_000), _number(14559, 5, 10_000)},
    **dict.fromkeys(
        ("pfsense/opnsense", "unifi", "omada", "ruckus", "ruijie", "grandstream", "cambium", "other"), _WISPR
    ),
}
LOGIN, FRAMED, ADMINISTRATIVE = 1, 2, 6


def _sent(answer: probe.Answer) -> set[tuple[int, int, bytes]]:
    found = {(0, k, v) for k, v in answer.attributes if k == 11}
    for kind, value in answer.attributes:
        if kind == 26:
            vendor, rest = int.from_bytes(value[:4]), value[4:]
            while rest:
                found.add((vendor, rest[0], rest[2 : rest[1]]))
                rest = rest[rest[1] :]
    return found


def test_every_brand_gets_its_own_answer(world: World) -> None:
    """The same person and plan, and a router that changes its brand. Also: what may look like an admin login."""
    from easyradius.core import access
    from easyradius.core.db import system_session
    from easyradius.core.models import Plan

    with system_session() as db:
        plan = db.get_one(Plan, world.plan)
        plan.down_kbps, plan.up_kbps = 10_000, 2_000
        access.write_plan_answers(db, plan)
    assert {r[0] for r in rows("SELECT key FROM app.brand_profiles")} == set(ON_THE_WIRE)
    world.person("sara", "pw-of-sara")
    for profile, expected in ON_THE_WIRE.items():
        world.run(
            "UPDATE app.devices SET brand_key = split_part(:p, '/', 1), profile = :p WHERE id = :d",
            p=profile, d=world.router,
        )  # fmt: skip
        answer = world.login("sara", "pw-of-sara")
        assert accepted(answer) and _sent(answer) == expected, (profile, _sent(answer))
        assert accepted(world.login("sara", "pw-of-sara", "mschap", service=FRAMED)), profile  # VPN
        assert accepted(world.login("sara", "pw-of-sara", service=LOGIN)), profile  # a hotspot names the phone
        unclear = world.login("sara", "pw-of-sara", service=LOGIN, mac=None)
        assert accepted(unclear) is (profile == "pfsense/opnsense"), profile
        assert refused(world.login("sara", "pw-of-sara", service=ADMINISTRATIVE)), profile


def test_only_the_code(world: World) -> None:
    """Some login pages ask for the code and nothing else."""
    world.voucher("k7m4rtdx")
    assert accepted(world.login("K7M4-RTDX", ""))
    world.person("sara", "pw-of-sara")
    assert refused(world.login("sara", ""))


def test_test_a_login(world: World, boss: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    """Through the interface, with the real login service."""
    from easyradius.core import access, system
    from easyradius.core.db import system_session
    from easyradius.core.models import Plan

    monkeypatch.setattr(system, "radius_login", lambda _db: system.Login("x", "x", SELF_SECRET))
    with system_session() as db:
        plan = db.get_one(Plan, world.plan)
        plan.down_kbps, plan.up_kbps = 10_000, 2_000
        access.write_plan_answers(db, plan)
    world.person("sara", "pw-of-sara")
    test = {"username": "sara", "password": "pw-of-sara", "device_id": world.router}
    found = boss("POST", "/tools/test-login", **test)
    assert (found["accepted"], found["reason"], found["plan"], found["down_kbps"]) == (True, "ok", "Staff", 10_000)
    assert found["sent"] == [{"name": "Mikrotik-Rate-Limit", "value": "2000k/10000k"}]
    found = boss("POST", "/tools/test-login", **{**test, "password": "no"})
    assert (found["accepted"], found["reason"], found["sent"]) == (False, "wrong_password", [])
    assert boss("POST", "/tools/test-login", **{**test, "method": "chap"})["reason"] == "method_not_supported"
    assert boss("POST", "/tools/test-login", username="nobody")["reason"] == "unknown_user"
    assert "pw-of-sara" not in str(boss("GET", "/audit-log"))
