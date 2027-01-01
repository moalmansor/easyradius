"""The pages about usage: live list, history, more data, special days, reports and messages. No login service runs here."""

import io
import json
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import openpyxl
import psycopg
import pytest
from conftest import make_admin, rows
from test_system import mail_settings, smtp  # noqa: F401

from easyradius.core import calendars, reports
from easyradius.core import helper as real_helper
from easyradius.core.config import config
from easyradius.core.errors import AppError
from easyradius.jobs import app as jobs
from easyradius.messaging import notices, sms

GB = 10**9


def force(sql: str, *values: object) -> None:
    with psycopg.connect(config().owner_database_url.replace("+psycopg", "")) as db:
        db.execute(sql, values)  # type: ignore[call-overload]


class Place:
    """A plan of 10 GB a month, a router, and Sara."""

    def __init__(self, boss) -> None:
        self.boss = boss
        self.plan = boss(
            "POST", "/plans", 201, name="Staff", down_kbps=10_000, up_kbps=2_000, data_limit_bytes=10 * GB
        )["id"]
        self.router = boss("POST", "/devices", 201, name="Hall", address="10.0.0.1", brand="mikrotik")["id"]
        self.sara = boss(
            "POST", "/users", 201, username="sara", full_name="Sara Ahmed", plan_id=self.plan, email="sara@example.com",
            phone="0770 123 4567",
        )["user"]["id"]  # fmt: skip

    def report(
        self, down: int = 0, up: int = 0, seconds: int = 60, status="Interim-Update", name="sara", session="A1"
    ) -> int:
        mac = f"02-00-00-00-00-{len(name):02X}"
        force(
            "SELECT radius.account(%s, '10.0.0.1', %s, %s, %s, %s, %s, '', 'Wireless-802.11', '', '192.168.1.5',"
            " %s::bigint, %s::bigint, %s::bigint, '', 0::bigint)",
            self.router, status, session, session, name, mac, seconds, up, down,
        )  # fmt: skip
        return rows("SELECT radacctid FROM radius.radacct WHERE acctuniqueid = :s", s=session)[0][0]


@pytest.fixture
def place(boss, helper) -> Place:
    return Place(boss)


@pytest.fixture
def answers(monkeypatch):
    """Plays the router: the next answers, and what it was asked."""
    asked: list[dict] = []

    def ask(action: str, timeout: float = 0, **data) -> dict:
        if action == "device_command":
            asked.append(data)
            return {"result": mood[0], "cause": None}
        return {"result": "ok"}

    mood = ["done"]
    monkeypatch.setattr(real_helper, "ask", ask)
    ask.asked, ask.mood = asked, mood  # type: ignore[attr-defined]
    return ask


# ---------------------------------------------------------------- live list and history
def test_live_list(boss, place):
    assert boss("GET", "/sessions/live") == {"items": [], "total": 0} | boss("GET", "/sessions/live")
    place.report(3 * GB, GB, 600)
    place.report(5, 5, 60, name="stranger", session="B1")
    found = boss("GET", "/sessions/live")
    assert found["total"] == 2
    one = boss("GET", "/sessions/live?q=ahmed")["items"][0]
    assert (one["name"], one["bytes_down"], one["bytes_up"], one["seconds"]) == ("Sara Ahmed", 3 * GB, GB, 600)
    assert one["device"] == "Hall" and one["ip"] == "192.168.1.5" and one["can_disconnect"] and one["can_change_speed"]
    for words, much in (("hall", 2), ("192.168", 2), ("02:00", 2), ("nobody", 0), ("%", 0), ("_", 0)):
        assert boss("GET", f"/sessions/live?q={words.replace('%', '%25')}")["total"] == much, words
    assert boss("GET", "/dashboard")["online"] == 2
    place.report(3 * GB, GB, 900, status="Stop")
    assert boss("GET", "/sessions/live")["total"] == 1


def test_history_goes_on_page_by_page(boss, place):
    for n in range(7):
        place.report(n, 0, 60 * n, session=f"S{n}", status="Stop")
    first = boss("GET", "/sessions/history?limit=5")
    assert len(first["items"]) == 5 and first["more"]
    second = boss("GET", f"/sessions/history?limit=5&more={first['more'].replace('+', '%2B')}")
    assert len(second["items"]) == 2 and second["more"] is None
    assert len({i["id"] for i in first["items"] + second["items"]}) == 7
    assert first["items"][0]["ended"]
    assert len(boss("GET", f"/sessions/history?user={place.sara}")["items"]) == 7


def test_phones_of_a_person(boss, place):
    force(
        "INSERT INTO app.client_devices (tenant_id, user_id, mac) SELECT tenant_id, id, '02:00:00:00:00:04' FROM app.users"
        " WHERE username = 'sara'"
    )
    place.report(1, 1)
    (phone,) = boss("GET", f"/users/{place.sara}/devices")
    assert phone["mac"] == "02:00:00:00:00:04" and phone["online"]


# ---------------------------------------------------------------- the two buttons
def test_disconnect_and_speed(boss, place, answers):
    number = place.report(1, 1)
    assert boss("POST", f"/sessions/{number}/speed", down_kbps=3000, up_kbps=1000)["result"] == "done"
    assert ["Mikrotik-Rate-Limit", "1000k/3000k"] in [list(a) for a in answers.asked[-1]["attributes"]]
    assert boss("GET", "/sessions/live")["items"][0]["speed"] == "custom"
    assert boss("POST", f"/sessions/{number}/speed", normal=True)["result"] == "done"
    assert ["Mikrotik-Rate-Limit", "2000k/10000k"] in [list(a) for a in answers.asked[-1]["attributes"]]
    assert boss("POST", f"/sessions/{number}/speed", 422)["fields"][0]["field"] == "down_kbps"
    assert boss("POST", f"/sessions/{number}/disconnect")["result"] == "done"
    answers.mood[0] = "no_answer"
    assert boss("POST", f"/users/{place.sara}/disconnect")["results"][0]["result"] == "no_answer"
    place.report(1, 1, status="Stop")
    assert boss("POST", f"/sessions/{number}/disconnect")["result"] == "over"
    assert boss("POST", f"/users/{place.sara}/disconnect")["results"] == []
    assert boss("POST", "/sessions/999999/disconnect", 404)["code"] == "not_found"
    actions = [r[0] for r in rows("SELECT action FROM app.audit_log WHERE object_label = 'sara'")]
    assert actions.count("session.disconnect") == 3 and actions.count("session.speed") == 2


def test_the_plan_is_slow_after_the_limit(boss, place, answers):
    boss("PATCH", f"/plans/{place.plan}", on_limit="slow", slow_down_kbps=512, slow_up_kbps=256)
    number = place.report(11 * GB, 0)
    boss("POST", f"/sessions/{number}/speed", down_kbps=3000, up_kbps=1000)
    boss("POST", f"/sessions/{number}/speed", normal=True)
    assert ["Mikrotik-Rate-Limit", "256k/512k"] in [list(a) for a in answers.asked[-1]["attributes"]]


# ---------------------------------------------------------------- more data
def test_more_data_and_undo(boss, place):
    path = f"/users/{place.sara}"
    place.report(9 * GB, 3 * GB)
    use = boss("GET", f"{path}/usage")
    assert (use["data"]["used"], use["data"]["limit"], use["state"]) == (12 * GB, 10 * GB, "data")
    assert use["data"]["ends"] and use["time"]["limit"] is None and use["days"][0]["bytes_down"] == 9 * GB
    added = boss("POST", f"{path}/add-allowance", bytes=5 * GB)
    use = boss("GET", f"{path}/usage")
    assert (use["data"]["limit"], use["data"]["extra"], use["state"]) == (15 * GB, 5 * GB, "ok")
    boss("POST", f"/undo/{added['id']}")
    assert boss("GET", f"{path}/usage")["data"]["limit"] == 10 * GB
    again = boss("POST", f"{path}/reset-usage")
    assert boss("GET", f"{path}/usage")["data"]["used"] == 0
    assert boss("POST", f"{path}/reset-usage", 409)["code"] == "nothing_used"
    boss("POST", f"/undo/{again['id']}")
    assert boss("GET", f"{path}/usage")["data"]["used"] == 12 * GB
    assert boss("POST", f"{path}/add-allowance", 409, seconds=3600)["code"] == "no_allowance"
    assert boss("POST", f"{path}/add-allowance", 422)["fields"][0]["field"] == "bytes"


def test_limits_of_one_person(boss, place):
    boss("PUT", f"/users/{place.sara}/overrides", data_limit_bytes=20 * GB, time_limit_seconds=7200)
    use = boss("GET", f"/users/{place.sara}/usage")
    assert use["data"]["limit"] == 20 * GB and use["time"]["limit"] == 7200
    boss("PUT", f"/users/{place.sara}/overrides", unlimited=["data"])
    assert boss("GET", f"/users/{place.sara}/usage")["data"]["limit"] is None


def test_slow_needs_a_speed(boss, place):
    assert boss("PATCH", f"/plans/{place.plan}", 422, on_limit="slow")["code"] == "slow_speed_missing"
    assert boss("GET", f"/plans/{place.plan}")["on_limit"] == "block"
    boss("PATCH", f"/plans/{place.plan}", on_limit="slow", slow_down_kbps=512, slow_up_kbps=256)
    boss("PATCH", f"/plans/{place.plan}", data_limit_bytes=None)
    assert boss("GET", f"/plans/{place.plan}")["data_limit_bytes"] is None


@pytest.mark.parametrize(
    ("kind", "zone", "at", "starts", "ends"),
    [
        ("day", "Asia/Baghdad", "2027-03-01 20:59Z", "2027-02-28 21:00Z", "2027-03-01 21:00Z"),  # a minute before midnight
        ("day", "Asia/Baghdad", "2027-03-01 21:00Z", "2027-03-01 21:00Z", "2027-03-02 21:00Z"),  # and at midnight
        ("day", "Europe/Berlin", "2027-03-28 10:00Z", "2027-03-27 23:00Z", "2027-03-28 22:00Z"),  # 23 hours long
        ("day", "Europe/Berlin", "2027-10-31 10:00Z", "2027-10-30 22:00Z", "2027-10-31 23:00Z"),  # 25 hours long
        ("month", "UTC", "2027-02-28 12:00Z", "2027-02-28 00:00Z", "2027-03-31 00:00Z"),  # the 31st in a short month
        ("month", "UTC", "2027-03-30 12:00Z", "2027-02-28 00:00Z", "2027-03-31 00:00Z"),
        ("month", "UTC", "2028-02-29 00:00Z", "2028-02-29 00:00Z", "2028-03-31 00:00Z"),  # a leap year
        ("month", "UTC", "2027-12-31 23:00Z", "2027-12-31 00:00Z", "2028-01-31 00:00Z"),  # a new year
        ("week", "UTC", "2027-01-03 23:59Z", "2026-12-28 00:00Z", "2027-01-04 00:00Z"),
        ("week", "UTC", "2027-01-04 00:00Z", "2027-01-04 00:00Z", "2027-01-11 00:00Z"),
    ],
)  # fmt: skip
def test_when_an_allowance_starts_again(kind, zone, at, starts, ends):
    (found,) = rows("SELECT * FROM app.period(:k, 31, 1, 0, :z, cast(:at AS timestamptz))", k=kind, z=zone, at=at)
    assert [f"{d.astimezone(UTC):%Y-%m-%d %H:%MZ}" for d in found] == [starts, ends]


# ---------------------------------------------------------------- special days
ICS = b"""BEGIN:VCALENDAR\r
VERSION:2.0\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20270321\r
DTEND;VALUE=DATE:20270324\r
SUMMARY:Spring\\, a very lo\r
 ng name\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20200714\r
RRULE:FREQ=YEARLY\r
SUMMARY:National day\r
BEGIN:VALARM\r
SUMMARY:not this\r
END:VALARM\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART:20270502T210000Z\r
DTEND:20270503T210000Z\r
SUMMARY:\xd8\xb9\xd9\x8a\xd8\xaf\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20190101\r
SUMMARY:Long ago\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:99999999\r
SUMMARY:Broken\r
END:VEVENT\r
END:VCALENDAR\r
"""


def test_calendar_files():
    found = calendars.read(ICS, "Asia/Baghdad", date(2027, 1, 1))
    assert [(e.name, str(e.first_day), str(e.last_day)) for e in found] == [
        ("Spring, a very long name", "2027-03-21", "2027-03-23"),
        ("عيد", "2027-05-03", "2027-05-03"),
        ("National day", "2027-07-14", "2027-07-14"),
    ]
    for content, code in ((b"hello", "calendar_unreadable"), (b"\xff\xfe\x00", "calendar_unreadable"),
                          (b"BEGIN:VCALENDAR\nEND:VCALENDAR", "calendar_empty")):  # fmt: skip
        with pytest.raises(AppError) as error:
            calendars.read(content, "UTC", date(2027, 1, 1))
        assert error.value.code == code
    many = b"".join(b"BEGIN:VEVENT\nDTSTART;VALUE=DATE:20270101\nSUMMARY:%d\nEND:VEVENT\n" % n for n in range(600))
    with pytest.raises(AppError) as error:
        calendars.read(b"BEGIN:VCALENDAR\n" + many, "UTC", date(2027, 1, 1))
    assert error.value.code == "calendar_too_large"


def test_special_days(boss, place):
    days = [{"name": "Eid", "first_day": "2099-03-01", "last_day": "2099-03-03"}]
    assert boss("GET", "/calendar") == {"items": [], "plans_with_hours": []}
    boss("POST", "/calendar", 201, days=days)
    one = boss("GET", "/calendar")["items"][0]
    assert one["kind"] == "closed" and one["site"] is None
    change = {**days[0], "kind": "other_hours", "start_time": "09:00", "end_time": "12:00", "plan_id": place.plan}
    assert boss("PUT", f"/calendar/{one['id']}", **change)["plan"] == "Staff"
    wrong = boss("POST", "/calendar", 422, days=[{**days[0], "last_day": "2099-02-01"}])
    assert wrong["fields"][0]["field"].endswith("last_day"), wrong
    boss("POST", "/calendar", 422, days=[{**days[0], "kind": "other_hours"}])
    answer = boss.http.post(
        "/api/v1/calendar/read-file", content=ICS, headers={"content-type": "application/octet-stream"}
    )
    assert answer.status_code == 200 and {"Spring, a very long name", "National day"} <= {
        e["name"] for e in answer.json()
    }
    hours = [{"weekdays": [1, 2, 3, 4, 5], "start": "08:00", "end": "16:00"}]
    boss("PATCH", f"/plans/{place.plan}", hours=hours)
    assert boss("GET", "/calendar")["plans_with_hours"] == ["Staff"]
    boss("DELETE", f"/calendar/{one['id']}")
    assert boss("GET", "/calendar")["items"] == []


# ---------------------------------------------------------------- numbers and reports
def test_dashboard(boss, place):
    place.report(2 * GB, GB)
    found = boss("GET", "/dashboard")
    assert (found["online"], found["bytes_today"], found["users"]) == (1, 3 * GB, 1)
    assert found["top"] == [{"user_id": place.sara, "kind": "person", "name": "Sara Ahmed", "bytes": 3 * GB}]
    assert sum(h["bytes"] for h in found["hours"]) == 3 * GB
    other = boss("POST", "/sites", 201, name="Branch")["id"]
    assert boss("GET", f"/dashboard?site={other}")["bytes_today"] == 0


def test_every_report_in_every_form(boss, place):
    place.report(2 * GB, GB, 7200)
    place.report(GB, 0, 60, name="=cmd|calc", session="B1")
    force("INSERT INTO radius.login_events (tenant_id, accepted, reason_code, username, source) SELECT id, false,"
          " 'wrong_password', 'sara', 'radius' FROM app.tenants")  # fmt: skip
    for key in reports.KEYS:
        found = boss("GET", f"/reports/{key}")
        assert found["rows"], key
        assert {c["key"] for c in found["columns"]} <= set(found["rows"][0])
        for form, start in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK"), ("pdf", b"%PDF")):
            answer = boss.http.get(f"/api/v1/reports/{key}/file?form={form}")
            assert answer.status_code == 200 and answer.content.startswith(start), (key, form)
            assert f".{form}" in answer.headers["content-disposition"]
    (first, *_) = boss("GET", "/reports/usage_user")["rows"]
    assert (
        first["user"] == "Sara Ahmed"
        and first["total"] == 3 * GB
        and first["time"] == 7200
        and first["id"] == place.sara
    )
    sheet = openpyxl.load_workbook(io.BytesIO(boss.http.get("/api/v1/reports/usage_user/file").content)).active
    assert [c.value for c in sheet[2]][-1] == 3 * GB  # a number, not a text
    assert not str(sheet["A3"].value).startswith("=")
    assert [r["hour"] for r in boss("GET", "/reports/busiest_hours")["rows"]] == list(range(24))
    assert boss("GET", "/reports/failed_logins")["rows"][0]["times"] == 1


def test_reports_ask_for_sensible_days(boss):
    assert boss("GET", "/reports/usage_day?first_day=2027-02-01&last_day=2027-01-01", 422)["code"] == "days_wrong"
    assert boss("GET", "/reports/usage_day?first_day=2001-01-01&last_day=2027-01-01", 422)["code"] == "days_too_many"
    assert boss("GET", "/reports/usage_day?first_day=2020-01-01&last_day=2020-01-07")["rows"] == []


def test_reasons_are_the_same_everywhere():
    """The files say the same as the pages."""
    from conftest import ROOT

    for language in ("en", "ar"):
        page = json.loads((ROOT.parent / f"frontend/src/locales/{language}/ui.json").read_text())["reason"]
        ours = json.loads((ROOT / f"easyradius/locales/{language}.json").read_text())["reasons"]
        assert ours == {k: v["title"] for k, v in page.items()}


@pytest.mark.parametrize(
    ("now", "zone", "rule", "expected"),
    [
        ("2027-01-01 04:59", "Asia/Baghdad", ("daily", None, 8, 0), "2027-01-01 05:00"),
        ("2027-01-01 05:00", "Asia/Baghdad", ("daily", None, 8, 0), "2027-01-02 05:00"),
        ("2027-01-01 12:00", "UTC", ("weekly", 1, 8, 0), "2027-01-04 08:00"),
        ("2027-01-31 12:00", "UTC", ("monthly", 31, 8, 0), "2027-02-28 08:00"),
        ("2027-03-27 12:00", "Europe/Berlin", ("daily", None, 8, 0), "2027-03-28 06:00"),
    ],
)  # fmt: skip
def test_when_a_report_is_sent(now, zone, rule, expected):
    at = datetime.fromisoformat(now).replace(tzinfo=UTC)
    assert f"{reports.next_run(at, zone, *rule):%Y-%m-%d %H:%M}" == expected


def test_what_a_report_is_about():
    day = date(2027, 3, 1)
    assert reports.period_of("daily", day) == (date(2027, 2, 28), date(2027, 2, 28))
    assert reports.period_of("weekly", day) == (date(2027, 2, 22), date(2027, 2, 28))
    assert reports.period_of("monthly", day) == (date(2027, 2, 1), date(2027, 2, 28))


def waiting(task: str) -> list[dict]:
    return [r[0] for r in rows("SELECT args FROM jobs.procrastinate_jobs WHERE task_name = :t ORDER BY id", t=task)]


def test_a_report_by_email(boss, place, smtp):  # noqa: F811
    data = {
        "report": "usage_user",
        "form": "pdf",
        "frequency": "weekly",
        "recipients": ["boss@example.com"],
        "language": "ar",
    }
    assert boss("POST", "/scheduled-reports", 422, **data)["code"] == "email_not_set_up"
    boss("PUT", "/settings/providers/email", **mail_settings(smtp))
    made = boss("POST", "/scheduled-reports", 201, **data)
    boss("POST", "/scheduled-reports", 422, **data, send_on=9)
    jobs.due_reports(0)
    assert waiting("send_report") == []  # not yet
    force("UPDATE app.scheduled_reports SET next_run_at = now() - interval '1 minute'")
    jobs.due_reports(0)
    jobs.due_reports(0)
    (args,) = waiting("send_report")  # once only
    jobs.send_report(**args)
    (letter,) = smtp.letters
    assert "application/pdf" in letter and "usage-user-" in letter
    assert boss("GET", "/scheduled-reports")[0]["last_sent_at"]
    force(
        "UPDATE app.scheduled_reports SET last_sent_at = NULL; UPDATE app.message_providers SET config = jsonb_set(config, '{port}', '9')"
    )
    jobs.send_report(**args)
    assert boss("GET", "/scheduled-reports")[0]["last_sent_at"] is None  # the mail server was away: not sent
    assert boss("GET", "/messages")[0]["status"] == "failed"
    boss("PUT", f"/scheduled-reports/{made['id']}", **data, enabled=False)
    jobs.send_report(**args)
    assert len(smtp.letters) == 1
    boss("DELETE", f"/scheduled-reports/{made['id']}")
    assert boss("GET", "/scheduled-reports") == []


# ---------------------------------------------------------------- messages
def test_messages_at_80_and_100_percent(boss, place, smtp):  # noqa: F811
    place.report(8 * GB, 0)
    jobs.user_messages(0)
    assert waiting("send_notice") == []  # nobody turned it on
    assert boss("PUT", "/settings/messages", 422, usage_email=True)["code"] == "email_not_set_up"
    boss("PUT", "/settings/providers/email", **mail_settings(smtp))
    boss("PUT", "/settings/messages", usage_email=True, language="en")
    jobs.user_messages(0)
    jobs.user_messages(0)
    (args,) = waiting("send_notice")
    jobs.send_notice(**args)
    jobs.send_notice(**args)  # a second time sends nothing
    (letter,) = smtp.letters
    assert "Subject: You have used 80% of your allowance" in letter and "sara@example.com" in letter
    place.report(10 * GB, 0)
    jobs.user_messages(0)
    assert len(waiting("send_notice")) == 2
    boss("POST", f"/users/{place.sara}/add-allowance", bytes=2 * GB)  # now 10 of 12 GB: 83%
    jobs.user_messages(0)
    assert len(waiting("send_notice")) == 3
    assert [m["event"] for m in boss("GET", "/messages")] == ["usage_80", "usage_100", "usage_80"]


def test_message_before_the_end(boss, place, smtp):  # noqa: F811
    boss("PUT", "/settings/providers/email", **mail_settings(smtp))
    boss("PUT", "/settings/messages", expiring_email=True, expiring_days=3)
    end = datetime.now(UTC) + timedelta(days=5)
    boss("PATCH", f"/users/{place.sara}", expires_at=end.isoformat())
    jobs.user_messages(0)
    assert waiting("send_notice") == []
    boss("PATCH", f"/users/{place.sara}", expires_at=(end - timedelta(days=3)).isoformat())
    jobs.user_messages(0)
    jobs.user_messages(0)
    (args,) = waiting("send_notice")
    assert args["values"]["days"] == "2"


def test_own_texts(boss, place):
    words = {"event": "usage_80", "channel": "sms", "language": "ar"}
    assert len(boss("GET", "/message-templates")) == 12
    assert boss("PUT", "/message-templates", 422, **words, body="{password}")["code"] == "placeholder_unknown"
    saved = boss("PUT", "/message-templates", **words, body="مرحبًا {name}: {percent}")
    assert saved["own"]
    shown = boss("POST", "/message-templates/preview", **words, body="مرحبًا {name}: {percent}")
    assert shown["body"] == "مرحبًا سارة أحمد: 80%" and shown["parts"] == 1
    assert boss("POST", "/message-templates/preview", **words, body="ا" * 71)["parts"] == 2
    assert not boss("POST", "/message-templates/reset", **words, body="x")["own"]
    mail = {"event": "usage_80", "channel": "email", "language": "en", "body": "Hi"}
    assert boss("PUT", "/message-templates", 422, **mail)["code"] == "subject_missing"


def test_a_name_can_not_bring_in_other_words():
    assert notices.fill("Hi {name}, {percent}", {"name": "{percent}", "percent": "80%"}) == "Hi {percent}, 80%"


@pytest.mark.parametrize(
    ("typed", "country", "expected"),
    [
        ("0770 123 4567", "964", "+9647701234567"), ("00964 770-123-4567", None, "+9647701234567"),
        ("+964 (770) 1234567", None, "+9647701234567"), ("٠٧٧٠١٢٣٤٥٦٧", "964", "+9647701234567"),
        ("0770 123 4567", None, None), ("123", "964", None), ("", "964", None), (None, None, None), ("+12 34;56", None, None),
    ],
)  # fmt: skip
def test_phone_numbers(typed, country, expected):
    assert sms.number(typed, country) == expected


def test_sms(boss, place, monkeypatch):
    sent = []
    reply = [(200, b'{"messages": [{"status": "0"}]}')]

    def answer(request):
        sent.append((request.full_url, request.data.decode(), dict(request.headers)))
        return reply[0]

    monkeypatch.setattr(sms, "_open", answer)
    path = "/settings/providers/sms"
    vonage = {"provider": "vonage", "account": "abc", "sender": "School", "country_code": "964"}
    assert boss("PUT", path, 422, **vonage)["code"] == "sms_secret_missing"
    assert boss("PUT", path, 422, provider="vonage", secret="s")["fields"][0]["field"] == "account"
    saved = boss("PUT", path, **vonage, secret="top-secret-1")
    assert saved["secret_set"] and "top-secret-1" not in json.dumps(saved)
    assert b"top-secret-1" not in bytes(
        rows("SELECT credentials_enc FROM app.message_providers WHERE channel = 'sms'")[0][0]
    )
    boss("POST", f"{path}/test", to="0770 123 4567")
    assert sent[0][0] == "https://rest.nexmo.com/sms/json" and "to=9647701234567" in sent[0][1]
    reply[0] = (200, b'{"messages": [{"status": "4", "error-text": "bad top-secret-1"}]}')
    refused = boss("POST", f"{path}/test", 422, to="0770 123 4567")
    assert refused["code"] == "sms_refused" and "top-secret-1" not in json.dumps(refused)
    assert boss("GET", path)["last_test_ok"] is False
    # The stored secret never goes to another address.
    other = {"provider": "other", "url": "https://sms.example.com/send", "to_field": "phone"}
    assert boss("PUT", path, 422, **other)["code"] == "sms_secret_again"
    boss("PUT", path, **other, secret="key-2")
    reply[0] = (202, b"queued")
    boss("POST", f"{path}/test", to="+9647701234567")
    url, body, headers = sent[-1]
    assert url == other["url"] and json.loads(body)["phone"] == "+9647701234567"
    assert headers["Authorization"] == "Bearer key-2"
    for wrong in ("http://sms.example.com/", "ftp://x/", "https://a b/"):
        boss("PUT", path, 422, provider="other", url=wrong, secret="x")
    boss("PUT", path, provider="other", url="https://127.0.0.1/x", secret="x")
    assert boss("POST", f"{path}/test", 422, to="+9647701234567")["code"] == "sms_address"
    # A message to a user.
    boss("PUT", path, **vonage, secret="s")
    boss("PUT", "/settings/messages", usage_sms=True)
    reply[0] = (200, b'{"messages": [{"status": "0"}]}')
    place.report(8 * GB, 0)
    jobs.user_messages(0)
    jobs.send_notice(**waiting("send_notice")[0])
    assert "to=9647701234567" in sent[-1][1] and boss("GET", "/messages")[0]["status"] == "sent"
    boss("DELETE", path)
    assert not boss("GET", "/settings/messages")["usage_sms"]


def test_redirects_are_not_followed():
    assert sms._NoRedirect().redirect_request() is None


# ---------------------------------------------------------------- organizations stay apart
def test_other_organizations_see_nothing(boss, place):
    number = place.report(GB, GB)
    boss("POST", "/calendar", 201, days=[{"name": "Eid", "first_day": "2099-03-01", "last_day": "2099-03-03"}])
    other = rows("INSERT INTO app.tenants (slug, name) VALUES ('other', 'Other') RETURNING id")[0][0]
    viewer = make_admin(boss, "other@example.com", "admin")
    force("UPDATE app.admins SET tenant_id = %s WHERE email = 'other@example.com'", UUID(str(other)))
    viewer.sign_in("other@example.com")
    assert viewer("GET", "/sessions/live")["total"] == 0
    assert viewer("GET", "/sessions/history")["items"] == [] and viewer("GET", "/calendar")["items"] == []
    assert viewer("GET", "/reports/usage_user")["rows"] == [] and viewer("GET", "/dashboard")["bytes_today"] == 0
    viewer("POST", f"/sessions/{number}/disconnect", 404)
    viewer("GET", f"/users/{place.sara}/usage", 404)


def test_command_port_of_a_router(boss, place):
    """Empty means: the usual port of the brand. It can be chosen for a new router and changed later."""
    made = boss("POST", "/devices", 201, name="Yard", address="10.0.0.9", brand="mikrotik", coa_port=1700)
    assert made["coa_port"] == 1700
    assert made["usual_coa_port"] == 3799
    assert boss("PATCH", f"/devices/{made['id']}", coa_port=None)["coa_port"] is None
