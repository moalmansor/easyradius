"""A short load test with 10,000 users and a real FreeRADIUS. Runs every week, not with the other tests: ER_LOAD=1.

The long one with the full targets belongs to Phase 7. Rates per second and seconds: ER_LOAD_LOGINS, ER_LOAD_REPORTS,
ER_LOAD_SECONDS."""

import ipaddress
import os
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import rows
from test_radius import LOGIN_KEY, SECRET, World, accepted, radius, world  # noqa: F401

from agent import probe
from easyradius.core import logins
from easyradius.core.config import config
from easyradius.radius.fr3.client import sign_in

pytestmark = pytest.mark.skipif(not os.environ.get("ER_LOAD"), reason="runs every week, see .github/workflows/load.yml")

PEOPLE, ROUTERS, WORKERS = 10_000, 20, 24
ADDRESSES = [str(ipaddress.ip_address("127.0.0.2") + n) for n in range(ROUTERS)]
LOGINS = int(os.environ.get("ER_LOAD_LOGINS", "100"))
REPORTS = int(os.environ.get("ER_LOAD_REPORTS", "35"))
SECONDS = int(os.environ.get("ER_LOAD_SECONDS", "30"))

# Two months of days and three weeks of connections and sign-ins, as a place with 10,000 people has them.
PAST = """
INSERT INTO radius.usage_daily (subject_id, subject_kind, day, site_id, plan_id, tenant_id, user_id, bytes_in,
    bytes_out, seconds, sessions)
  SELECT u.id, 'user', current_date - d, %(site)s, u.plan_id, u.tenant_id, u.id, 1000000 * d, 5000000 * d, 3600, 2
  FROM app.users u, generate_series(0, 59) d;
INSERT INTO radius.usage_hourly (subject_id, subject_kind, hour_start, device_id, tenant_id, site_id, plan_id,
    bytes_in, bytes_out, seconds)
  SELECT u.id, 'user', date_trunc('hour', now()) - h * interval '1 hour', %(router)s, u.tenant_id, %(site)s, u.plan_id,
    1000000, 5000000, 600
  FROM app.users u, generate_series(0, 23) h;
INSERT INTO radius.radacct (acctsessionid, acctuniqueid, username, nasipaddress, acctstarttime, acctupdatetime,
    acctstoptime, acctsessiontime, acctinputoctets, acctoutputoctets, callingstationid, tenant_id, site_id, device_id,
    user_id, plan_id, closed_by)
  SELECT 'old', gen_random_uuid()::text, u.username, '127.0.0.2', now() - d * interval '1 day' - interval '2 hours',
    now() - d * interval '1 day', CASE WHEN d > 0 THEN now() - d * interval '1 day' END, 7200, 1000000, 5000000,
    'AA-BB-CC-00-00-02', u.tenant_id, %(site)s, %(router)s, u.id, u.plan_id, CASE WHEN d > 0 THEN 'router' END
  FROM app.users u, generate_series(0, 19) d;
INSERT INTO radius.login_events (at, tenant_id, site_id, device_id, user_id, username, method, accepted, reason_code)
  SELECT now() - d * interval '1 hour', u.tenant_id, %(site)s, %(router)s, u.id, u.username, 'pap', d %% 9 > 0,
    CASE WHEN d %% 9 > 0 THEN 'ok' ELSE 'wrong_password' END
  FROM app.users u, generate_series(0, 29) d;
"""


def _fill(world: World) -> None:  # noqa: F811
    for address in ADDRESSES[1:]:
        world.new_router(address, sync=False)
    world.sync()
    key, plain = bytes.fromhex(LOGIN_KEY), logins.nt_hash("load-password-1")
    world.run("UPDATE app.plans SET data_limit_bytes = 9000000000000, data_period = 'month'")
    people = [(uuid.uuid4(), n) for n in range(PEOPLE)]
    with psycopg.connect(config().owner_database_url.replace("+psycopg", "")) as db, db.cursor() as cursor:
        with cursor.copy("COPY app.users (id, tenant_id, plan_id, username, full_name) FROM STDIN") as copy:
            for person, n in people:
                copy.write_row((person, world.tenant, world.plan, f"load{n}", f"Person Number{n}"))
        with cursor.copy("COPY app.user_credentials (user_id, nt_hash_enc) FROM STDIN") as copy:
            for person, _ in people:
                copy.write_row((person, logins.seal(plain, person, key)))
        for statement in PAST.split(";\n")[:-1]:
            cursor.execute(statement, {"site": world.site, "router": uuid.UUID(world.router)})  # type: ignore[arg-type]
    with psycopg.connect(config().owner_database_url.replace("+psycopg", ""), autocommit=True) as db:
        db.execute("ANALYZE")


def _slow(times: list[float]) -> float:
    """95% were faster than this, in milliseconds."""
    return statistics.quantiles(times, n=20)[-1] * 1000


def _pages(boss) -> dict[str, float]:
    someone = boss("GET", "/users?q=load77")["items"][0]["id"]
    today = time.strftime("%Y-%m-%d", time.gmtime())
    first = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 29 * 86400))
    found = {}
    for path in (
        "/dashboard", "/users", "/users?q=number99", "/sessions/live", "/sessions/live?q=load99", "/sessions/history",
        "/sessions/history?q=load99", "/logins?result=failed", "/logins?q=load99", f"/users/{someone}/usage",
        *(f"/reports/{key}?first_day={first}&last_day={today}" for key in
          ("usage_user", "usage_plan", "usage_site", "usage_day", "busiest_hours", "failed_logins")),
    ):  # fmt: skip
        begin = time.perf_counter()
        boss("GET", path)
        found[path.split("&")[0]] = time.perf_counter() - begin
    return found


def test_ten_thousand_people(world: World, boss, capsys) -> None:  # noqa: F811
    _fill(world)
    pages = _pages(boss)

    def login(n: int) -> float | None:
        mac = f"02-00-{n >> 24 & 255:02X}-{n >> 16 & 255:02X}-{n >> 8 & 255:02X}-{n & 255:02X}"
        target = probe.Target("127.0.0.1", SECRET)
        begin = time.perf_counter()
        answer = sign_in(
            target,
            f"load{n % PEOPLE}",
            "load-password-1",
            "pap",
            ((31, mac.encode()),),
            source=ADDRESSES[n % ROUTERS],
            timeout=3.0,
        )
        return time.perf_counter() - begin if accepted(answer) else None

    def report(n: int) -> float | None:
        values = ((40, (3).to_bytes(4)), (44, f"load{n % 500}".encode()), (1, f"load{n % 500}".encode()),
                  (42, (n * 1000).to_bytes(4)), (43, (n * 5000).to_bytes(4)), (46, (n // 500 * 300).to_bytes(4)))  # fmt: skip
        begin = time.perf_counter()
        answer = probe.exchange(
            probe.Target("127.0.0.1", SECRET, 1813), probe.ACCOUNTING_REQUEST, values,
            source=ADDRESSES[n % 500 % ROUTERS], sealed=False, timeout=3.0,
        )  # fmt: skip
        return time.perf_counter() - begin if answer else None

    for n in range(ROUTERS):  # FreeRADIUS lets one new address per second in
        while login(n) is None:
            pass
    jobs = sorted(
        [(n / LOGINS, login, n + ROUTERS) for n in range(LOGINS * SECONDS)]
        + [(n / REPORTS, report, n + 1) for n in range(REPORTS * SECONDS)],
        key=lambda job: job[0],
    )
    begin = time.perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        found = []
        for at, kind, n in jobs:
            time.sleep(max(0.0, begin + at - time.perf_counter()))
            found.append((kind, pool.submit(kind, n)))
    took = time.perf_counter() - begin
    signed = [future.result() for kind, future in found if kind is login]
    told = [future.result() for kind, future in found if kind is report]
    fast, quick = [t for t in signed if t is not None], [t for t in told if t is not None]
    with capsys.disabled():
        print(f"\n{len(signed)} logins and {len(told)} reports in {took:.1f} seconds")  # noqa: T201
        print(f"logins:  95% under {_slow(fast):.0f} ms, {len(signed) - len(fast)} without a yes")  # noqa: T201
        print(f"reports: 95% under {_slow(quick):.0f} ms, {len(told) - len(quick)} without an answer")  # noqa: T201
        for path, seconds in sorted(pages.items(), key=lambda p: -p[1]):
            print(f"{seconds * 1000:6.0f} ms  {path}")  # noqa: T201  # noqa: T201
    assert len(fast) == len(signed), rows("SELECT reason_code, count(*) FROM radius.login_events GROUP BY 1")
    assert len(quick) == len(told)
    assert took < SECONDS * 1.1, "this machine could not send as fast as it should"
    assert _slow(fast) < 100
    assert max(pages.values()) < 1.5, pages  # leaves half a second of the 2 seconds for the way and the browser
