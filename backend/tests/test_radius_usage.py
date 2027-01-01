"""Allowances, special days, disconnect and speed changes: real reports, and a router that answers our commands."""

import hashlib
import json
import socket
import subprocess
import threading
import time
from collections.abc import Iterator

import psycopg
import pytest
from conftest import ADMIN_URL, rows
from test_radius import SECRET, World, accepted, radius, refused, world  # noqa: F401

from agent import actions as agent_actions
from agent import probe
from easyradius.core.config import config

GB = 1 << 30
TIMEOUT, CLASS = 27, 25


def number(kind: int, value: int) -> tuple[int, bytes]:
    return kind, value.to_bytes(4)


def used(bytes_in: int, bytes_out: int, seconds: int, late: int = 0) -> list[tuple[int, bytes]]:
    return [
        number(42, bytes_in % 2**32), number(52, bytes_in >> 32), number(43, bytes_out % 2**32),
        number(53, bytes_out >> 32), number(46, seconds), *([number(41, late)] if late else []),
    ]  # fmt: skip


def force(sql: str) -> None:
    """Changes what the application itself may not change, to play that time has passed."""
    with psycopg.connect(config().owner_database_url.replace("+psycopg", "")) as db:
        db.execute(sql)  # type: ignore[call-overload]


def seconds_left(answer: probe.Answer | None) -> int | None:
    assert answer is not None
    value = dict(answer.attributes).get(TIMEOUT)
    return int.from_bytes(value) if value else None


def sign(data: bytes) -> bytes:
    return hashlib.md5(data, usedforsecurity=False).digest()


class Router(threading.Thread):
    """Listens like a router on port 3799. `mood`: accept, refuse or silent."""

    def __init__(self, address: str = "127.0.0.2") -> None:
        super().__init__(daemon=True)
        self.mood = "accept"
        self.heard: list[tuple[int, dict[int, bytes], list[bytes]]] = []
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.settimeout(0.2)
        self.socket.bind((address, 3799))
        self.over = False
        self.start()

    def run(self) -> None:
        while not self.over:
            try:
                request, sender = self.socket.recvfrom(4096)
            except TimeoutError:
                continue
            # RFC 5176: the request is signed like a report about a connection.
            assert request[4:20] == sign(request[:4] + bytes(16) + request[20:] + SECRET.encode())
            attributes = probe._attributes(request)
            self.heard.append((request[0], dict(attributes), [v for k, v in attributes if k == 26]))
            if self.mood == "silent":
                continue
            body = b"" if self.mood == "accept" else probe._attribute(101, (503).to_bytes(4))
            head = bytes([request[0] + (1 if self.mood == "accept" else 2), request[1]]) + (20 + len(body)).to_bytes(2)
            self.socket.sendto(head + sign(head + request[4:20] + body + SECRET.encode()) + body, sender)


@pytest.fixture
def router(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[Router]:  # noqa: F811
    from test_radius import _agent

    from easyradius.core import helper

    def run(*command: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
        """The same radclient, but the one next to FreeRADIUS."""
        return subprocess.run(
            ["docker", "exec", world.log, *command], capture_output=True, text=True, timeout=timeout, check=False
        )

    monkeypatch.setattr(agent_actions, "run", run)
    monkeypatch.setattr(
        helper, "ask", lambda action, timeout=0, **data: _agent().handle(action, json.loads(json.dumps(data)))
    )
    real = Router()
    yield real
    real.over = True
    real.join()
    real.socket.close()


def work(world: World) -> list[tuple[str, str, str]]:  # noqa: F811
    """What the worker does with the commands that the database asked for."""
    from easyradius.core import access, commands
    from easyradius.core.db import system_session
    from easyradius.core.models import Device

    with system_session() as db:
        for device in db.query(Device):
            access.set_device_password(device, SECRET)
    found = []
    for (command,) in rows("SELECT id FROM radius.device_commands WHERE status = 'pending' ORDER BY id"):
        with system_session() as db:
            commands.run_waiting(db, command)
        found += [
            tuple(r) for r in rows("SELECT kind, cause, status FROM radius.device_commands WHERE id = :i", i=command)
        ]
    return found


def start(world: World, session: str = "s1", **who: str) -> None:  # noqa: F811
    answer = world.login("sara", "pw-of-sara", **who)  # type: ignore[arg-type]
    assert accepted(answer), world.reason()
    assert answer is not None
    extra = (number(8, 0x0A000005), (CLASS, dict(answer.attributes)[CLASS]))
    assert world.account(1, session, who.get("mac", "AA-BB-CC-00-00-01"), "sara", *extra) == 5


def report(world: World, kind: int, session: str, *values: tuple[int, bytes], mac: str = "AA-BB-CC-00-00-01") -> None:  # noqa: F811
    assert world.account(kind, session, mac, "sara", *values) == 5


def totals() -> tuple[int, int]:
    found = rows(
        "SELECT coalesce(sum(bytes_in + bytes_out), 0)::bigint, coalesce(sum(seconds), 0)::bigint FROM radius.usage_hourly"
    )
    for table in ("usage_daily", "usage_totals"):
        what = "bytes_total), sum(seconds_total" if table == "usage_totals" else "bytes_in + bytes_out), sum(seconds"
        again = rows(f"SELECT sum({what}) FROM radius.{table}")
        assert [int(v or 0) for v in again[0]] == [int(v) for v in found[0]], table
    return int(found[0][0]), int(found[0][1])


def test_data_is_counted_exactly(world: World) -> None:  # noqa: F811
    world.person("sara", "pw-of-sara")
    start(world)
    report(
        world, 3, "s1", *used(3 * GB, 5 * GB + 7, 300)
    )  # more than 4 GB: the counter of the router has started again
    assert totals() == (8 * GB + 7, 300)
    report(world, 3, "s1", *used(3 * GB, 5 * GB + 7, 300))  # the same report twice
    assert totals() == (8 * GB + 7, 300)
    report(world, 2, "s1", *used(3 * GB + 1, 6 * GB, 600))
    assert totals() == (9 * GB + 1, 600)
    report(world, 3, "s1", *used(3 * GB, 5 * GB + 7, 300, late=400))  # an old report that comes after the end
    assert totals() == (9 * GB + 1, 600)
    assert rows("SELECT closed_by, acctstoptime IS NOT NULL FROM radius.radacct") == [("router", True)]
    # The router uses the same number again for another connection.
    force(
        "UPDATE radius.radacct SET acctstarttime = acctstarttime - interval '1 hour', acctstoptime = acctstoptime - interval '1 hour', acctupdatetime = acctupdatetime - interval '1 hour'"
    )
    report(world, 1, "s1")
    report(world, 3, "s1", *used(10, 10, 20))
    assert rows("SELECT count(*), count(acctstoptime) FROM radius.radacct") == [(2, 1)]
    assert totals()[0] == 9 * GB + 21
    assert rows("SELECT sum(sessions) FROM radius.usage_daily")[0][0] == 2


def test_data_used_up_blocks(world: World, router: Router) -> None:  # noqa: F811
    plan = world.new_plan("Ten", data_limit_bytes=10 * GB, data_period="month")
    sara = world.person("sara", "pw-of-sara", plan_id=plan)
    answer = world.login("sara", "pw-of-sara")
    assert answer is not None
    vendor = {(v[4], int.from_bytes(v[6:10])) for k, v in answer.attributes if k == 26}
    assert {(17, 10 * GB % 2**32), (18, 2)} <= vendor  # Mikrotik-Total-Limit and -Gigawords
    start(world)
    report(world, 3, "s1", *used(4 * GB, 4 * GB, 300))
    assert work(world) == []
    report(world, 3, "s1", *used(5 * GB, 5 * GB, 600))
    assert work(world) == [("disconnect", "data_used_up", "done")]
    code, said, _vendor = router.heard[0]
    assert (code, said[1], said[44], said[8]) == (40, b"sara", b"s1", bytes([10, 0, 0, 5]))
    assert refused(world.login("sara", "pw-of-sara"))
    assert world.reason() == "data_used_up_month"
    for method in ("mschap",):
        assert refused(world.login("sara", "pw-of-sara", method))
        assert world.reason() == "data_used_up_month"
    report(world, 3, "s1", *used(5 * GB, 5 * GB + 1, 660))
    assert work(world) == []  # not again within five minutes
    # The admin gives one GB more.
    start_of = "(SELECT data_starts FROM radius.allowance(:u, NULL))"
    world.run(
        f"INSERT INTO app.allowance_adjustments (user_id, kind, amount, period_start) VALUES (:u, 'extra_data', {GB}, {start_of})",
        u=sara,
    )
    assert accepted(world.login("sara", "pw-of-sara"))
    world.run("DELETE FROM app.allowance_adjustments")
    assert refused(world.login("sara", "pw-of-sara"))
    world.run(
        f"INSERT INTO app.allowance_adjustments (user_id, kind, amount, period_start) VALUES (:u, 'reset_data', {10 * GB + 1}, {start_of})",
        u=sara,
    )
    assert accepted(world.login("sara", "pw-of-sara"))
    world.run("DELETE FROM app.allowance_adjustments")
    world.run("INSERT INTO app.user_overrides (user_id, unlimited) VALUES (:u, '{data}')", u=sara)
    assert accepted(world.login("sara", "pw-of-sara"))


def test_data_used_up_slows_down(world: World, router: Router) -> None:  # noqa: F811
    from easyradius.core import access
    from easyradius.core.db import system_session
    from easyradius.core.models import Plan

    speeds = {"down_kbps": 9000, "up_kbps": 3000, "on_limit": "slow", "slow_down_kbps": 512, "slow_up_kbps": 256}
    plan = world.new_plan("Slow", data_limit_bytes=GB, data_period="month", **speeds)
    with system_session() as db:
        access.load_brands(db)
        access.write_plan_answers(db, db.get_one(Plan, plan))
    world.person("sara", "pw-of-sara", plan_id=plan)
    start(world)
    report(world, 3, "s1", *used(GB, 0, 300))
    assert work(world) == [("change_speed", "slow", "done")]
    code, _said, vendor = router.heard[0]
    assert code == 43
    assert [v[6:] for v in vendor] == [b"256k/512k"]
    assert rows("SELECT speed_mode FROM radius.radacct") == [("slow",)]
    answer = world.login("sara", "pw-of-sara")
    assert answer is not None
    assert b"256k/512k" in [v[6:] for k, v in answer.attributes if k == 26]
    assert dict(answer.attributes)[CLASS].endswith(b":slow")
    # The next month begins: the normal speed comes back without a new sign-in.
    force("UPDATE radius.usage_hourly SET hour_start = hour_start - interval '35 days'")
    force("DELETE FROM radius.device_commands")
    world.run("SELECT radius.check_connections()")
    assert work(world) == [("change_speed", "normal", "done")]
    assert [v[6:] for v in router.heard[1][2]] == [b"3000k/9000k"]
    assert rows("SELECT speed_mode FROM radius.radacct") == [("normal",)]
    # A router that refuses a new speed loses the connection instead.
    router.mood = "refuse"
    force("UPDATE radius.usage_hourly SET hour_start = date_trunc('hour', now())")
    force("DELETE FROM radius.device_commands")
    world.run("SELECT radius.check_connections()")
    report(world, 3, "s1", *used(GB + 1, 0, 400))
    assert work(world) == [("change_speed", "slow", "refused")]
    assert work(world) == [("disconnect", "new_speed", "refused")]
    assert rows("SELECT DISTINCT error_cause FROM radius.device_commands") == [("Session-Context-Not-Found",)]


def test_a_new_speed_reaches_open_connections(world: World, router: Router) -> None:  # noqa: F811
    from easyradius.core import access
    from easyradius.core.db import system_session
    from easyradius.core.models import Plan

    plan = world.new_plan("Staff 2", down_kbps=9000, up_kbps=3000)
    with system_session() as db:
        access.load_brands(db)
        access.write_plan_answers(db, db.get_one(Plan, plan))
    sara = world.person("sara", "pw-of-sara", plan_id=plan)
    start(world)

    def heard() -> list[bytes]:
        world.run("SELECT radius.check_connections()")
        before = len(router.heard)
        work(world)
        return [v[6:] for _code, _said, vendor in router.heard[before:] for v in vendor]

    assert heard() == []  # nothing has changed
    world.run("UPDATE app.plans SET down_kbps = 5000 WHERE id = :p", p=plan)
    assert heard() == [b"3000k/5000k"]
    assert heard() == []  # only once
    world.run("UPDATE app.plans SET down_kbps = 6000 WHERE id = :p", p=plan)
    assert heard() == [b"3000k/6000k"]  # a second change does not wait
    world.run("INSERT INTO app.user_overrides (user_id, up_kbps) VALUES (:u, 1000)", u=sara)
    assert heard() == [b"1000k/6000k"]
    world.run("UPDATE app.user_overrides SET unlimited = '{speed}'")
    assert len(heard()) == 1
    # A router that refuses keeps the connection, and is not asked again and again.
    router.mood = "refuse"
    world.run("DELETE FROM app.user_overrides")
    assert heard() == [b"3000k/6000k"]
    force("DELETE FROM radius.device_commands")
    assert heard() == []
    assert rows("SELECT speed_mode, acctstoptime, told_down_kbps FROM radius.radacct") == [("normal", None, 6000)]


def test_a_router_that_says_nothing(world: World, router: Router) -> None:  # noqa: F811
    sara = world.person("sara", "pw-of-sara")
    start(world)
    router.mood = "silent"
    world.run("UPDATE app.users SET status = 'paused' WHERE id = :u", u=sara)
    world.run("SELECT radius.check_connections(ARRAY[cast(:u AS uuid)])", u=sara)
    assert work(world) == [("disconnect", "paused", "no_answer")]
    assert len(router.heard) == 3  # three tries


def test_time_allowance(world: World, router: Router) -> None:  # noqa: F811
    plan = world.new_plan("Hours", time_limit_seconds=7200, time_period="total")
    world.person("sara", "pw-of-sara", plan_id=plan)
    assert seconds_left(world.login("sara", "pw-of-sara")) == 7200
    start(world)
    report(world, 3, "s1", *used(1, 1, 5000))
    assert seconds_left(world.login("sara", "pw-of-sara")) == 2200
    report(world, 3, "s1", *used(1, 1, 7300))
    assert work(world) == [("disconnect", "time_used_up", "done")]
    assert refused(world.login("sara", "pw-of-sara"))
    assert world.reason() == "time_used_up_total"
    # A new plan begins with nothing used.
    world.run(
        "UPDATE app.users SET plan_id = :p", p=world.new_plan("Again", time_limit_seconds=3600, time_period="total")
    )
    assert seconds_left(world.login("sara", "pw-of-sara")) == 3600


def test_sign_in_just_before_the_reset(world: World) -> None:  # noqa: F811
    """What is left today, and then the time of tomorrow."""
    zone = "Etc/GMT-14" if time.gmtime().tm_hour == 9 else "UTC"
    world.run("UPDATE app.tenants SET time_zone = :z", z=zone)
    hour = rows("SELECT extract(hour FROM now() AT TIME ZONE :z)::integer", z=zone)[0][0]
    plan = world.new_plan("Day", time_limit_seconds=86400, time_period="day", reset_hour=(hour + 1) % 24)
    world.person("sara", "pw-of-sara", plan_id=plan)
    left = seconds_left(world.login("sara", "pw-of-sara"))
    until_reset = rows("SELECT 3600 - extract(epoch FROM now())::bigint % 3600")[0][0]
    assert left is not None and abs(left - until_reset - 86400) <= 3


def test_one_code_many_people_have_own_allowances(world: World, router: Router) -> None:  # noqa: F811
    plan = world.new_plan("Code", data_limit_bytes=GB, data_period="total")
    world.voucher("conf2027", people_per_code=5, plan_id=plan)
    one, two = "AA-BB-CC-00-00-01", "AA-BB-CC-00-00-02"
    for n, mac in enumerate((one, two)):
        assert accepted(world.login("conf2027", "conf2027", mac=mac))
        assert world.account(1, f"c{n}", mac, "conf2027") == 5
    assert world.account(3, "c0", one, "conf2027", *used(GB, 0, 60)) == 5
    assert work(world) == [("disconnect", "data_used_up", "done")]
    assert refused(world.login("conf2027", "conf2027", mac=one))
    assert world.reason() == "data_used_up_total"
    assert accepted(world.login("conf2027", "conf2027", mac=two))


def test_closed_days_and_other_hours(world: World, router: Router) -> None:  # noqa: F811
    sara = world.person("sara", "pw-of-sara")
    world.run(
        "INSERT INTO app.plan_hours (plan_id, weekdays, start_time, end_time) VALUES (:p, '{1,2,3,4,5,6,7}', '00:00', '00:00')",
        p=world.plan,
    )
    start(world)
    add = (
        "INSERT INTO app.calendar_exceptions (tenant_id, name, first_day, last_day, kind, start_time, end_time, site_id, plan_id)"
        " VALUES (:t, :n, current_date - 1, current_date + :d, :k, :a, :b, :s, :p)"
    )
    none = {"t": world.tenant, "a": None, "b": None, "s": None, "p": None}
    world.run(add, **{**none, "n": "Eid", "d": 3, "k": "closed"})
    world.run("SELECT radius.check_connections()")
    assert work(world) == [("disconnect", "closed_day", "done")]
    assert refused(world.login("sara", "pw-of-sara"))
    assert rows("SELECT reason_code, technical_detail FROM radius.login_events ORDER BY id DESC LIMIT 1")[0] == (
        "closed_day",
        "Eid",
    )
    # The most exact one wins: a rule for this site beats the one for everybody, and one for the plan beats both.
    world.run(
        add, **{**none, "n": "Open here", "d": 3, "k": "other_hours", "a": "00:00", "b": "00:00", "s": world.site}
    )
    assert accepted(world.login("sara", "pw-of-sara"))
    world.run(add, **{**none, "n": "Exams", "d": 9, "k": "closed", "p": world.plan})
    assert refused(world.login("sara", "pw-of-sara"))
    # A plan without allowed hours is always open.
    world.run("UPDATE app.users SET plan_id = :p WHERE id = :u", p=world.new_plan("Always"), u=sara)
    assert accepted(world.login("sara", "pw-of-sara"))


def test_silent_routers_and_restarts(world: World) -> None:  # noqa: F811
    world.person("sara", "pw-of-sara")
    start(world)
    report(world, 3, "s1", *used(100, 0, 60))
    force(
        "UPDATE radius.radacct SET acctupdatetime = now() - interval '20 minutes', acctstarttime = now() - interval '30 minutes'"
    )
    world.run("SELECT radius.close_silent()")
    assert rows("SELECT closed_by FROM radius.radacct") == [("silence",)]
    report(world, 3, "s1", *used(300, 0, 1800))  # it was only the line that was down
    assert rows("SELECT closed_by, acctstoptime FROM radius.radacct") == [(None, None)]
    assert totals() == (300, 1800)
    assert world.account(7, "-") == 5
    assert rows("SELECT closed_by FROM radius.radacct") == [("restart",)]


def test_reports_wait_while_the_database_is_away(world: World) -> None:  # noqa: F811
    world.person("sara", "pw-of-sara")
    start(world)
    with psycopg.connect(ADMIN_URL, autocommit=True) as db:
        db.execute("ALTER ROLE er_radius NOLOGIN")
        db.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'er_radius'")
        try:
            report(world, 3, "s1", *used(1000, 0, 60))
            report(world, 2, "s1", *used(5000, 0, 90))
            time.sleep(4)
            assert totals() == (0, 0)
        finally:
            db.execute("ALTER ROLE er_radius LOGIN")
    for _ in range(60):
        if totals()[0] == 5000:
            break
        time.sleep(0.5)
    assert totals() == (5000, 90)
    late = rows("SELECT closed_by, now() - acctstoptime > interval '3 seconds' FROM radius.radacct")
    assert late == [("router", True)]  # the time when it happened, not when it was saved
