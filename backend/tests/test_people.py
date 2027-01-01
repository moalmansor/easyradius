"""Users, limits, files, vouchers and Undo, through the same API that the web page uses."""

import io
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest
from conftest import Browser, make_admin, rows

from easyradius.core import access, logins, tables
from easyradius.core.db import system_session


@pytest.fixture
def plans(boss, helper):
    made = {}
    for name, more in {
        "Staff": {"down_kbps": 50_000, "up_kbps": 20_000},
        "Students": {"down_kbps": 10_000, "up_kbps": 5_000, "max_devices": 2},
        "Guests": {"valid_for_seconds": 86400, "down_kbps": 5_000},
    }.items():
        made[name] = boss("POST", "/plans", 201, name=name, **more)["id"]
    return made


def send(one: Browser, path: str, content: bytes, expect: int = 200):
    answer = one.http.post(f"/api/v1{path}", content=content, headers={"content-type": "application/octet-stream"})
    assert answer.status_code == expect, answer.text
    return answer.json()


def table(*lines: str) -> bytes:
    return "\n".join(lines).encode()


def add(one: Browser, username: str, **more):
    return one("POST", "/users", 201, username=username, **more)


def items(kind: str, owner: str, profile: str = "mikrotik"):
    return [tuple(r) for r in rows(
        f"SELECT attribute, value FROM app.{kind}_reply_items WHERE {kind}_id = :o AND profile = :p ORDER BY position",
        o=owner, p=profile,
    )]  # fmt: skip


def test_two_admins_make_plans_at_the_same_moment(boss, plans):
    """It failed once: both plans got the same place in the list."""
    others = [make_admin(boss, f"admin{n}@example.com", "admin") for n in range(5)]
    with ThreadPoolExecutor(5) as together:
        made = list(together.map(lambda n: others[n]("POST", "/plans", 201, name=f"Plan {n}"), range(5)))
    assert len({p["id"] for p in made}) == 5
    assert [p for (p,) in rows("SELECT priority FROM app.plans ORDER BY 1")] == list(range(1, 9))


def test_add_and_change_a_user(boss, plans):
    made = add(boss, "sara", full_name="Sara Ali", email="sara@example.com", reference_number="17")
    user = made["user"]
    assert re.fullmatch(r"[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}", made["password"])
    assert not set(made["password"]) & set("0o1li")
    assert user["plan"] == "Staff"  # the first plan is the one for new users
    assert user["status"] == "active" and user["online"] is False
    assert boss("POST", "/users", 409, username="SARA")["fields"][0]["field"] == "username"
    assert boss("POST", "/users", 409, username="other", reference_number="17")["code"] == "number_in_use"
    assert "No spaces" in boss("POST", "/users", 422, username="sara ali")["fields"][0]["message"]
    changed = boss("PATCH", f"/users/{user['id']}", plan_id=plans["Students"], phone="+9647701234567")
    assert changed["plan"] == "Students" and changed["full_name"] == "Sara Ali"
    # The record of changes names the change, not the phone number.
    entry = boss("GET", "/audit-log?q=sara&action=user.changed")["items"][0]
    assert entry["changes"] == {"phone": {"from": None, "to": "•••"}, "plan": {"from": "Staff", "to": "Students"}}
    assert "7701234567" not in str(boss("GET", "/audit-log"))


def test_passwords_are_never_kept_readable(boss, plans):
    user = add(boss, "sara", password="a-Long-Password-9")["user"]
    assert user["password_kind"] == "nt" and user["works_with"] == ["pap", "mschap"]
    stored = rows("SELECT nt_hash_enc, pbkdf2_sha256, generated_secret_enc FROM app.user_credentials")[0]
    assert stored[1] is None and stored[2] is None
    with system_session() as db:
        from uuid import UUID

        hashed = logins.unseal(stored[0], UUID(user["id"]), logins.key(db))
    assert hashed == logins.nt_hash("a-Long-Password-9")
    assert hashed not in stored[0]
    # Only a guest page: a stronger way of storing is possible.
    ways = {"secure_wifi": False, "guest_page": True, "vpn": False, "cable": False}
    assert boss("PUT", "/settings/connections", **ways)["need_new_password"] == 0
    assert boss("POST", f"/users/{user['id']}/reset-password", password="another-Long-1")["password"] is None
    user = boss("GET", f"/users/{user['id']}")
    assert user["password_kind"] == "pbkdf2" and user["works_with"] == ["pap"]
    assert boss("PUT", "/settings/connections", **{**ways, "vpn": True})["need_new_password"] == 1
    # For old VPN devices the system makes one and can keep it readable, encrypted.
    boss("POST", f"/users/{user['id']}/reset-password", 422, kind="vpn", password="chosen-by-me")
    made = boss("POST", f"/users/{user['id']}/reset-password", kind="vpn")["password"]
    assert made and boss("GET", f"/users/{user['id']}")["works_with"] == ["pap", "mschap", "chap"]
    everything = str(boss("GET", "/audit-log")) + str(rows("SELECT * FROM app.user_credentials"))
    assert made not in everything and "a-Long-Password-9" not in everything


def test_limits_of_one_person(boss, plans):
    user = add(boss, "sara")["user"]["id"]
    assert items("plan", plans["Staff"]) == [("Mikrotik-Rate-Limit", "20000k/50000k")]
    assert items("user", user) == []
    boss("PUT", f"/users/{user}/overrides", down_kbps=80_000)
    assert items("user", user) == [("Mikrotik-Rate-Limit", "20000k/80000k")]
    boss("PATCH", f"/plans/{plans['Staff']}", up_kbps=10_000)  # the empty field follows the plan
    assert items("user", user) == [("Mikrotik-Rate-Limit", "10000k/80000k")]
    boss("POST", "/users/bulk", action="move", ids=[user], confirm=1, plan_id=plans["Students"])
    assert items("user", user) == [("Mikrotik-Rate-Limit", "5000k/80000k")]
    boss("PUT", f"/users/{user}/overrides", unlimited=["speed"])
    assert items("user", user) == []
    assert boss("PUT", f"/users/{user}/overrides")["limits"]["unlimited"] == []
    assert rows("SELECT count(*) FROM app.user_overrides")[0][0] == 0


def test_list_search_and_filters(boss, plans):
    for name in ("ali", "omar", "lina"):
        add(boss, name, full_name=f"{name.title()} Hart", plan_id=plans["Students"])
    add(boss, "sara", expires_at="2020-01-01T00:00:00Z", phone="077 12_34")
    ids = {u["username"]: u["id"] for u in boss("GET", "/users")["items"]}
    boss("POST", "/users/bulk", action="pause", ids=[ids["ali"]], confirm=1, until="2100-01-01T00:00:00Z")
    boss("POST", "/users/bulk", action="disable", ids=[ids["omar"]], confirm=1)

    def names(query: str) -> list[str]:
        return [u["username"] for u in boss("GET", f"/users?{query}")["items"]]

    assert names("") == ["ali", "lina", "omar", "sara"]
    assert names("sort=-name") == ["sara", "omar", "lina", "ali"]
    assert names("q=hart&status=active") == ["lina"]
    assert names("q=12_34") == ["sara"] and names("q=12334") == [] and names("q=%25") == []
    assert names("status=paused") == ["ali"] and names("status=disabled") == ["omar"]
    assert names("status=expired") == ["sara"]
    assert names(f"plan={plans['Staff']}") == ["sara"]
    assert names("status=online") == [] and len(names("status=offline")) == 4
    assert boss("GET", "/users?limit=2&offset=2")["total"] == 4


def test_delete_and_undo(boss, plans):
    one, two = add(boss, "ali")["user"]["id"], add(boss, "omar")["user"]["id"]
    done = boss("POST", "/users/bulk", action="delete", ids=[one, two], confirm=2)
    assert done["changed"] == 2
    boss("GET", f"/users/{one}", 404)
    assert boss("GET", "/users?status=deleted")["total"] == 2
    boss("POST", f"/undo/{done['id']}")
    assert boss("GET", "/users")["total"] == 2
    assert boss("POST", f"/undo/{done['id']}", 409)["code"] == "nothing_to_undo"
    # Somebody else took the name in the meantime.
    done = boss("POST", "/users/bulk", action="delete", ids=[one], confirm=1)
    add(boss, "ali")
    assert boss("POST", f"/undo/{done['id']}", 409)["code"] == "username_in_use"
    # After 24 hours it is over, and in the night the rows go.
    done = boss("POST", "/users/bulk", action="delete", ids=[two], confirm=1)
    rows(
        "UPDATE app.bulk_operations SET undo_until = now() - interval '1 s', created_at = now() - interval '25 h' RETURNING 1"
    )
    rows("UPDATE app.users SET deleted_at = now() - interval '25 h' WHERE deleted_at IS NOT NULL RETURNING 1")
    assert boss("POST", f"/undo/{done['id']}", 409)["code"] == "nothing_to_undo"
    with system_session() as db:
        access.purge_deleted(db)
    assert rows("SELECT username FROM app.users") == [("ali",)]
    assert rows("SELECT count(*) FROM app.bulk_operations")[0][0] == 0


def test_change_many(boss, plans):
    for n in range(5):
        add(boss, f"s{n}", plan_id=plans["Students"], expires_at="2030-01-01T00:00:00Z" if n else None)
    chosen = {"status": "active", "plan": plans["Students"]}
    answer = boss("POST", "/users/bulk", 409, action="disable", filter=chosen, confirm=4)
    assert answer["code"] == "list_changed" and "5 people" in answer["title"]
    assert boss("GET", "/users?status=disabled")["total"] == 0
    done = boss("POST", "/users/bulk", action="extend", filter=chosen, confirm=5, days=7)
    assert (done["changed"], done["skipped"]) == (4, 1)
    assert rows("SELECT DISTINCT expires_at::date::text FROM app.users WHERE expires_at IS NOT NULL") == [
        ("2030-01-08",)
    ]
    boss("POST", f"/undo/{done['id']}")
    assert rows("SELECT DISTINCT expires_at::date::text FROM app.users WHERE expires_at IS NOT NULL") == [
        ("2030-01-01",)
    ]
    boss("POST", "/users/bulk", 422, action="move", ids=[], confirm=1)


def test_helpdesk(boss, plans):
    one = make_admin(boss, "help@example.com", "helpdesk")
    user = add(boss, "sara", expires_at="2030-01-01T00:00:00Z")["user"]["id"]
    assert one("POST", f"/users/{user}/reset-password")["password"]
    done = one("POST", f"/users/{user}/extend", days=7)
    one("POST", f"/undo/{done['id']}")
    one("POST", "/users/bulk", 403, action="delete", ids=[user], confirm=1)
    other = boss("POST", "/users/bulk", action="disable", ids=[user], confirm=1)
    one("POST", f"/undo/{other['id']}", 403)
    forever = add(boss, "ali")["user"]["id"]
    assert one("POST", f"/users/{forever}/extend", 422, days=7)["code"] == "no_end_date"


# ---------------------------------------------------------------- files
def test_import_shows_every_mistake_first(boss, plans):
    add(boss, "omar")
    found = send(boss, "/users/import", table(
        "User name,Full name,Email,Number,Plan,Ends on,Password,Shoe size",
        "lina.h,Lina Hart,lina@example.com,1204,students,2030-06-30,,38",
        "omar,,,,,,,", "lina h,,,,,,,", "twin,,,,,,,", "TWIN,,,,,,,", ",No Name,,,,,,",
        "a1,,not-an-email,,,,,", "a2,,,,Teachers,,,", "a3,,,,,30.13.2030,,", "a4,,,,,,short,", "a5,,,,,30/06/2030,,",
    ))  # fmt: skip
    assert (found["ready"], found["new"], found["wrong"]) == (2, 2, 9)
    assert [(p["row"], p["code"]) for p in found["problems"]] == [
        (3, "name_taken"), (4, "name_wrong"), (5, "twice"), (6, "twice"), (7, "name_needed"), (8, "email_wrong"),
        (9, "plan_unknown"), (10, "date_wrong"), (11, "password_wrong"),
    ]  # fmt: skip
    assert found["problems"][1]["suggestion"] == "lina.h"
    assert found["ignored"] == ["Shoe size"]
    assert boss("GET", "/users")["total"] == 1  # nothing is saved yet
    done = boss("POST", f"/users/import/{found['id']}/apply")
    assert done["new"] == 2 and {p["username"] for p in done["passwords"]} == {"lina.h", "a5"}
    lina = boss("GET", "/users?q=lina")["items"][0]
    assert lina["plan"] == "Students" and lina["expires_at"] == "2030-07-01T00:00:00Z"
    assert boss("POST", f"/users/import/{found['id']}/apply", 409)["code"] == "preview_gone"
    boss("POST", f"/undo/{done['id']}")
    assert boss("GET", "/users")["total"] == 1


def test_import_updates_people_only_when_asked(boss, plans):
    add(boss, "omar", full_name="Omar", phone="1")
    content = table("username;name;phone;plan", "omar;Omar Said;;Students", "new;New;2;")
    assert send(boss, "/users/import", content)["wrong"] == 1
    found = send(boss, "/users/import?update=true", content)
    assert (found["new"], found["changed"], found["wrong"]) == (1, 1, 0)
    done = boss("POST", f"/users/import/{found['id']}/apply")
    row = rows("SELECT full_name, phone FROM app.users WHERE username = 'omar'")[0]
    assert tuple(row) == ("Omar Said", "1")  # empty cells change nothing
    boss("POST", f"/undo/{done['id']}")
    assert rows("SELECT full_name FROM app.users WHERE username = 'omar'")[0][0] == "Omar"


def test_passwords_in_a_file_wait_encrypted(boss, plans):
    found = send(boss, "/users/import", table("username,password", "ali,Secret-Word-77"))
    assert "Secret-Word-77" not in str(found)
    assert "Secret-Word-77" not in str(rows("SELECT * FROM app.bulk_operations"))
    assert boss("POST", f"/users/import/{found['id']}/apply")["passwords"] == []
    assert rows("SELECT parameters FROM app.bulk_operations")[0][0] == {}


def test_arabic_and_excel(boss, plans):
    answer = boss.http.get("/api/v1/users/import/template?language=ar")
    sheet = openpyxl.load_workbook(io.BytesIO(answer.content)).active
    assert sheet.sheet_view.rightToLeft and sheet["A1"].value == "اسم المستخدم"
    found = send(boss, "/users/import", answer.content)
    assert (found["ready"], found["wrong"], found["ignored"]) == (1, 0, [])
    windows = "اسم المستخدم;الاسم;تاريخ الانتهاء\nسارة;سارة علي;٣٠/٠٦/٢٠٣٠".replace("٣٠/٠٦/٢٠٣٠", "30/06/2030")
    found = send(boss, "/users/import", windows.encode("cp1256"))
    assert found["sample"][0]["full_name"] == "سارة علي" and found["ready"] == 1


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"PK\x03\x04 broken", "file_unreadable"), (b"username\n", "file_empty"),
        (b"who,what\na,b", "column_missing"), (b"username\n" + b"\n".join(b"u%d" % n for n in range(5001)), "file_too_large"),
    ],
)  # fmt: skip
def test_wrong_files(boss, helper, content, code):
    assert send(boss, "/users/import", content, 422)["code"] == code


def test_cells_cannot_become_formulas():
    content = tables.write_csv([["=1+1", "+964", "ok", "-5", "@x"]]).decode()
    assert content.strip("\ufeff\r\n") == "'=1+1,'+964,ok,'-5,'@x"


def test_year_change(boss, plans):
    people = {n: add(boss, f"s{n}", reference_number=str(1000 + n), plan_id=plans["Students"])["user"]["id"]
              for n in range(4)}  # fmt: skip
    add(boss, "boss", reference_number="1", plan_id=plans["Staff"])
    add(boss, "no-number", plan_id=plans["Students"])
    usual = send(boss, "/users/year-change", table("Student number", "1000"))
    assert (usual["plans"], usual["leaves"]) == ([plans["Students"]], 3)  # never somebody of the staff
    found = send(boss, f"/users/year-change?plans={plans['Students']}", table(
        "Student number,Class,End date", "1000,Staff,2031-06-30", "1001,Students,", "9999,Staff,", "1002,Nowhere,",
    ))  # fmt: skip
    assert (found["moves"], found["leaves"], found["wrong"]) == (2, 1, 2)
    assert [p["code"] for p in found["problems"]] == ["number_unknown", "plan_unknown"]
    assert found["leaving"][0]["username"] == "s3"
    done = boss("POST", f"/users/year-change/{found['id']}/apply", disable_missing=True)
    assert done["changed"] == 3
    assert boss("GET", f"/users/{people[0]}")["plan"] == "Staff"
    assert boss("GET", f"/users/{people[3]}")["status"] == "disabled"
    assert boss("GET", f"/users/{people[2]}")["status"] == "active"  # its row was wrong, so it is left alone
    boss("POST", f"/undo/{done['id']}")
    assert boss("GET", f"/users/{people[0]}")["plan"] == "Students"
    assert boss("GET", "/users?status=disabled")["total"] == 0


# ---------------------------------------------------------------- vouchers
def test_vouchers(boss, plans):
    batch = boss("POST", "/voucher-batches", 201, plan_id=plans["Guests"], quantity=50)
    assert (batch["unused"], batch["in_use"], batch["valid_for_seconds"]) == (50, 0, 86400)
    found = boss("GET", "/vouchers?limit=100")
    assert found["total"] == 50 and len({v["code"] for v in found["items"]}) == 50
    for v in found["items"]:
        assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", v["code"]) and not set(v["code"]) & set("01OIL")
    one, two, three = found["items"][:3]
    assert boss("POST", "/vouchers/cancel", ids=[one["id"]])["changed"] == 1
    rows(
        "UPDATE app.users SET first_login_at = now(), expires_at = now() + interval '1 h' WHERE id = :i RETURNING 1",
        i=two["id"],
    )
    rows("UPDATE app.users SET first_login_at = now(), expires_at = now() WHERE id = :i RETURNING 1", i=three["id"])
    batch = boss("GET", "/voucher-batches")[0]
    assert [batch[k] for k in ("unused", "in_use", "expired", "cancelled")] == [47, 1, 1, 1]
    for state, code in (("cancelled", one), ("in_use", two), ("expired", three)):
        assert [v["code"] for v in boss("GET", f"/vouchers?status={state}")["items"]] == [code["code"]]
    assert boss("GET", f"/vouchers?q={one['code'].lower()}")["total"] == 1
    assert boss("GET", "/users")["total"] == 0  # codes are not in the list of people
    boss("POST", "/vouchers/cancel", ids=[one["id"]], cancelled=False)
    assert boss("GET", "/vouchers?status=cancelled")["total"] == 0


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("layout", ["a4", "receipt"])
def test_cards(boss, plans, language, layout):
    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (400, 100), "teal").save(picture, "PNG")
    answer = boss.http.put("/api/v1/settings/organization/logo", content=picture.getvalue(),
                           headers={"content-type": "application/octet-stream"})  # fmt: skip
    assert answer.status_code == 200, answer.text
    boss("PUT", "/settings/vouchers", login_page="http://10.0.0.1/login", wifi_name="Al Noor Guests")
    batch = boss("POST", "/voucher-batches", 201, plan_id=plans["Guests"], quantity=13,
                 use_before="2100-01-01T00:00:00Z")  # fmt: skip
    answer = boss.http.get(f"/api/v1/voucher-batches/{batch['id']}/print?layout={layout}&language={language}")
    assert answer.status_code == 200 and answer.content.startswith(b"%PDF-")
    assert answer.content.count(b"/Type /Page\n") == (2 if layout == "a4" else 13)
    boss("PUT", "/settings/vouchers", 422, login_page="javascript:alert(1)")


def test_the_weak_part_of_pillow_is_never_used():
    """CVE-2026-137940 sits in ImageMath. ci.yml leaves it out of the scan for this reason."""
    import PIL

    site = Path(PIL.__file__).parent.parent
    ours = Path(__file__).parent.parent
    files = [*site.rglob("*.py"), *(ours / "easyradius").rglob("*.py"), *(ours / "agent").rglob("*.py")]
    using = [str(f) for f in files if "ImageMath" in f.read_text(encoding="utf-8", errors="replace")]
    assert using == [str(site / "PIL/ImageMath.py")]


def test_logo_is_drawn_again(boss):
    bad = b"\x89PNG\r\n\x1a\n<script>"
    answer = boss.http.put("/api/v1/settings/organization/logo", content=bad,
                           headers={"content-type": "application/octet-stream"})  # fmt: skip
    assert answer.status_code == 422 and answer.json()["code"] == "picture_unreadable"
    boss("GET", "/settings/organization/logo", 404)
