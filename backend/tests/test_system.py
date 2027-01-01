"""Texts, secrets, email, certificates, settings, health, backups and the command line."""

import json
import re
import socketserver
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import PASSWORD, Browser, rows
from cryptography.exceptions import InvalidTag

import easyradius
from easyradius import backup, cli
from easyradius.core import configure, crypto, health, helper, i18n, system, webcert
from easyradius.core.db import system_session
from easyradius.core.errors import STATUS, AppError
from easyradius.messaging import email
from easyradius.radius.fr3.server import FreeRadius3, quoted
from easyradius.radius.interface import ApplyResult, ServerOptions, ServerStatus, SystemLogin

SOURCE = Path(easyradius.__file__).parent


# ---------------------------------------------------------------- texts
def test_both_languages_have_the_same_texts():
    english, arabic = i18n._texts("en"), i18n._texts("ar")
    assert {g: set(t) for g, t in english.items()} == {g: set(t) for g, t in arabic.items()}
    for group, texts in english.items():
        for key, text in texts.items():
            other = arabic[group][key]
            assert sorted(re.findall(r"{(\w+)}", text)) == sorted(re.findall(r"{(\w+)}", other)), key
            assert re.search(r"[\u0600-\u06ff]", other), key


def test_every_error_has_words():
    code = "\n".join(p.read_text() for p in SOURCE.rglob("*.py"))
    used = set(re.findall(r'AppError\(\s*"(\w+)"', code)) | set(STATUS)
    used |= {name for pair in re.findall(r'AppError\("(\w+)" if .*? else "(\w+)"', code) for name in pair}
    known = {k.split(".")[0] for k in i18n._texts("en")["errors"]}
    assert used <= known
    assert known - used <= {"lets_encrypt_failed", "change_not_applied"}  # chosen with a variable


def test_language_choice():
    assert i18n.choose(None, "fr;q=0.9, ar-IQ;q=0.8") == "ar"
    assert i18n.choose("de", None) == "en"


def test_errors_speak_arabic():
    answer = Browser(language="ar").sign_in("a@example.com", "x", 401)
    assert answer["title"] == "البريد الإلكتروني أو كلمة المرور غير صحيحة."
    answer = Browser(language="ar").sign_in("not an email", "x", 422)
    assert answer["fields"][0]["field"] == "email"
    assert "sara@example.com" in answer["fields"][0]["message"]


def test_validation_does_not_repeat_the_password(browser):
    answer = browser.http.post("/api/v1/auth/login", json={"email": "x", "password": "my secret value"})
    assert "my secret value" not in answer.text


# ---------------------------------------------------------------- secrets
def test_encrypted_values_belong_to_their_place():
    sealed = crypto.encrypt(b"secret", "secrets.a.None")
    assert b"secret" not in sealed
    assert crypto.decrypt(sealed, "secrets.a.None") == b"secret"
    with pytest.raises(InvalidTag):
        crypto.decrypt(sealed, "secrets.b.None")
    assert crypto.encrypt(b"secret", "x") != crypto.encrypt(b"secret", "x")


def test_codes_are_easy_to_read():
    text = "".join(crypto.readable_code(4, 5) for _ in range(200))
    assert not set(text) & set("0o1liO")


def test_system_login_is_stable_and_encrypted():
    with system_session() as db:
        one = system.radius_login(db)
    with system_session() as db:
        assert system.radius_login(db) == one
    stored = b"".join(r[0] for r in rows("SELECT value_enc FROM app.secrets"))
    assert one.password.encode() not in stored and one.secret.encode() not in stored


# ---------------------------------------------------------------- FreeRADIUS configuration
def test_configuration():
    files = FreeRadius3().build_config(
        ServerOptions("postgresql://er_radius:abc@db:5433/easyradius", SystemLogin("u", "pw", "shared"), ipv6=True)
    )
    everything = "\n".join(files.values())
    assert all(text.startswith("# managed by EasyRADIUS") for text in files.values())
    assert everything.count("require_message_authenticator = yes") == 4  # our own logins and "status", IPv4 and IPv6
    assert everything.count("limit_proxy_state = yes") == 4
    assert "read_clients = no" in everything and "suppress_secrets = yes" in everything
    assert "ipv6addr = ::" in files["sites-enabled/main"]
    assert "pw" not in re.findall(r'"([^"]*)"', everything)  # the test password is not in any file


@pytest.mark.parametrize("bad", ['a"b', "a\nb", "a b", "${x}", "%{x}", "", "a\\"])
def test_values_that_would_change_the_configuration(bad):
    with pytest.raises(ValueError, match="cannot be written"):
        quoted(bad)


@pytest.fixture
def fake_helper(monkeypatch):
    """Answers like the root helper; `answers` chooses what it says."""
    calls: list[tuple[str, dict]] = []
    answers = {"config_apply": "active", "config_test": "active", "web_certificate": "active"}

    def ask(action: str, timeout: float = 1, **data: object) -> dict:
        calls.append((action, data))
        return {"result": answers[action], "output": "details"}

    monkeypatch.setattr(helper, "ask", ask)
    return calls, answers


def test_versions_are_kept(fake_helper):
    calls, answers = fake_helper
    with system_session() as db:
        assert configure.apply(db, "one").result is ApplyResult.ACTIVE
        assert configure.apply(db, "same").output == "nothing to change"
        assert len(calls) == 1
        answers["config_apply"] = "rolled_back"
        assert configure.apply(db, "bad", force=True).result is ApplyResult.ROLLED_BACK
        answers["config_apply"] = "active"
        configure.apply(db, "three", force=True)
        configure.restore(db, None, "back")
    found = rows("SELECT reason, status FROM app.config_versions ORDER BY id")
    assert found == [("one", "superseded"), ("bad", "rolled_back"), ("three", "superseded"), ("back", "active")]
    assert calls[-1][1]["files"] == calls[0][1]["files"]


def test_only_one_change_at_a_time(fake_helper):
    with configure._alone(), system_session() as db, pytest.raises(AppError, match="busy"):
        configure.apply(db, "two")


# ---------------------------------------------------------------- email
class Smtp(socketserver.ThreadingTCPServer):
    """A tiny mail server: enough of SMTP to see what arrives."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self) -> None:
        self.letters: list[str] = []
        super().__init__(("127.0.0.1", 0), SmtpTalk)


class SmtpTalk(socketserver.StreamRequestHandler):
    server: Smtp

    def say(self, text: str) -> None:
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self) -> None:
        self.say("220 test")
        while line := self.rfile.readline().decode().strip():
            word = line.split()[0].upper()
            if word == "EHLO":
                self.say("250-test\r\n250-SMTPUTF8\r\n250 AUTH PLAIN")
            elif word == "AUTH":
                self.say("235 ok" if line.endswith("AGJvdABnb29k") else "535 no")
            elif word == "RCPT":
                self.say("550 no such person" if "refused" in line else "250 ok")
            elif word == "DATA":
                self.say("354 go")
                letter = b""
                while not letter.endswith(b"\r\n.\r\n"):
                    letter += self.rfile.readline()
                self.server.letters.append(letter.decode())
                self.say("250 ok")
            elif word == "QUIT":
                self.say("221 bye")
                return
            else:
                self.say("250 ok")


@pytest.fixture
def smtp():
    with Smtp() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


def mail_settings(smtp: Smtp, **more: object) -> dict:
    port = smtp.server_address[1]
    return {"host": "127.0.0.1", "port": port, "security": "none", "from_address": "wifi@example.com", **more}


def test_email_settings(boss, smtp):
    path = "/settings/providers/email"
    assert boss("GET", path)["configured"] is False
    assert boss("POST", f"{path}/test", 422, to="a@example.com")["code"] == "email_not_set_up"
    boss("PUT", path, **mail_settings(smtp, username="bot", password="good"))
    found = boss("GET", path)
    assert found["password_set"] is True and "password" not in found
    boss("POST", f"{path}/test", to="a@example.com")
    assert boss("GET", path)["last_test_ok"] is True
    assert "Subject: Test email from EasyRADIUS" in smtp.letters[0]
    assert b"good" not in rows("SELECT credentials_enc FROM app.message_providers")[0][0]
    log = boss("GET", "/audit-log?action=settings")["items"]
    assert log[0]["changes"]["password"]["to"] == "•••" and "good" not in json.dumps(log)
    # A stored password never goes to another server.
    moved = {**mail_settings(smtp, username="bot"), "host": "localhost"}
    assert boss("PUT", path, 422, **moved)["code"] == "email_password_again"
    boss("PUT", path, **mail_settings(smtp, username="bot", from_name="School"))  # same server: password stays
    assert boss("GET", path)["password_set"] is True


@pytest.mark.parametrize(
    ("change", "to", "code"),
    [
        ({"username": "bot", "password": "bad"}, "a@example.com", "email_sign_in_refused"),
        ({"security": "starttls"}, "a@example.com", "email_no_encryption"),
        ({}, "refused@example.com", "email_address_refused"),
        ({"port": 1}, "a@example.com", "email_server_unreachable"),
    ],
)
def test_email_errors_say_what_to_do(boss, smtp, change, to, code):
    boss("PUT", "/settings/providers/email", **mail_settings(smtp, **change))
    assert boss("POST", "/settings/providers/email/test", 422, to=to)["code"] == code
    assert boss("GET", "/settings/providers/email")["last_test_ok"] is False


def test_forgotten_password_by_email(boss, smtp):
    """From the button to the letter: the job really runs."""
    from easyradius.jobs.app import app

    boss("PUT", "/settings/providers/email", **mail_settings(smtp))
    Browser(language="ar")("POST", "/auth/forgot-password", email="mona@example.com")
    with app.replace_connector(_async_connector()) as worker_app:
        worker_app.run_worker(wait=False, queues=["messages"], install_signal_handlers=False, listen_notify=False)
    assert rows("SELECT status FROM app.messages") == [("sent",)]
    from email import message_from_string, policy

    letter = message_from_string(smtp.letters[0], policy=policy.default)
    assert letter["Subject"] == "اختر كلمة مرور جديدة"
    assert 'dir="rtl"' in letter.get_body(("html",)).get_content()
    token = re.search(r"reset-password#(\S+)", letter.get_body(("plain",)).get_content())
    assert token
    Browser()("POST", "/auth/reset-password", token=token[1], password="green-table-cloud-17")


def _async_connector():
    import procrastinate

    from easyradius.jobs.app import _connection

    return procrastinate.PsycopgConnector(**_connection())


def test_names_cannot_add_headers():
    sender = email.SmtpSettings(host="h", from_address="a@example.com")
    letter = email.compose("reset", "en", sender, "b@example.com", name="<b>x</b>", link="https://x")
    html = letter.get_body(("html",)).get_content()
    assert "<b>x</b>" not in html
    with pytest.raises(ValueError, match="pattern"):
        email.SmtpSettings(host="h", from_address="a@example.com", from_name="x\r\nBcc: y@example.com")


# ---------------------------------------------------------------- web certificate
def test_upload_checks(fake_helper, boss):
    one, other = webcert.make_self_signed(["wifi.example.com"]), webcert.make_self_signed(["x.example.com"])
    path = "/certificates/web"

    def code(**data: object) -> str:
        return boss("POST", path, 422, mode="upload", **data)["code"]

    assert code() == "certificate_missing"
    assert code(certificate="x", key=one[1]) == "certificate_unreadable"
    assert code(certificate=one[0], key="x") == "key_unreadable"
    assert code(certificate=one[0], key=other[1]) == "certificate_key_mismatch"
    for when, name in ((timedelta(days=900), "certificate_expired"), (timedelta(days=-2), "certificate_not_yet_valid")):
        with pytest.raises(AppError, match=name):
            webcert.check_upload(*one, now=datetime.now(UTC) + when)
    assert fake_helper[0] == []
    boss("POST", path, mode="upload", name="WiFi.Example.com", certificate=one[0], key=one[1])
    assert boss("GET", path)["name"] == "wifi.example.com"
    text = json.dumps(boss("GET", "/audit-log")) + json.dumps(boss("GET", path))
    assert "PRIVATE KEY" not in text
    boss.http.headers["host"] = "wifi.example.com"  # the name is known from now on
    boss("GET", "/me")


def test_lets_encrypt_that_fails_changes_nothing(fake_helper, boss):
    fake_helper[1]["web_certificate"] = "rolled_back"
    answer = boss("POST", "/certificates/web", 422, mode="lets_encrypt", name="wifi.example.com")
    assert answer["code"] == "lets_encrypt_failed"
    assert boss("GET", "/certificates/web")["mode"] == "self_signed"
    assert boss("POST", "/certificates/web", 422, mode="lets_encrypt")["code"] == "name_missing"


def test_self_made_certificate():
    from cryptography import x509

    found = x509.load_pem_x509_certificate(webcert.make_self_signed(["203.0.113.7", "::1", "wifi.local"])[0].encode())
    names = found.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert [str(n) for n in names.get_values_for_type(x509.IPAddress)] == ["203.0.113.7", "::1"]
    assert (found.not_valid_after_utc - found.not_valid_before_utc).days <= 826


# ---------------------------------------------------------------- settings
def test_settings(boss):
    good = {"name": "School", "time_zone": "Asia/Baghdad", "default_language": "ar", "digits": "arabic"}
    boss("PATCH", "/settings/organization", **good)
    assert boss("GET", "/me")["organization"]["time_zone"] == "Asia/Baghdad"
    answer = boss("PATCH", "/settings/organization", 422, **{**good, "time_zone": "Mars"})
    assert answer["fields"] == [{"field": "time_zone", "message": "Choose a time zone from the list."}]
    limits = {"require_two_factor": False, "idle_minutes": 120, "total_hours": 1}
    assert boss("PATCH", "/settings/security", 422, **limits)["fields"][0]["field"] == "idle_minutes"
    boss("PATCH", "/settings/security", 422, **{**limits, "idle_minutes": 1})


# ---------------------------------------------------------------- health
class Radius:
    def __init__(self, answering=True, version="3.2.11", login="accepted", services=None):
        self.state = ServerStatus(answering, version, "1", services or {"freeradius": "active"})
        self.answer = login

    def status(self, _login):
        return self.state

    def test_login(self, *_a):
        from easyradius.radius.interface import LoginResult

        return LoginResult(self.answer)


@pytest.mark.parametrize(
    ("radius", "key", "state"),
    [
        (Radius(), "logins", "ok"),
        (Radius(answering=False), "logins", "problem"),
        (Radius(login="refused"), "logins", "problem"),
        (Radius(version="3.2.10"), "freeradius_version", "problem"),
        (Radius(version="3.2.12"), "freeradius_version", "ok"),
        (Radius(services={"caddy": "failed"}), "services", "problem"),
    ],
)
def test_health(boss, monkeypatch, radius, key, state):
    monkeypatch.setattr(health, "radius_server", lambda: radius)
    with system_session() as db:
        system.radius_login(db)
        monkeypatch.setattr(system, "radius_login", lambda _db: SystemLogin("u", "p", "s"))
        health.run_all(db)
        health.run_all(db)
    found = boss("GET", "/health")
    assert {c["key"]: c["status"] for c in found["checks"]}[key] == state
    assert found["checks"][0]["key"] == "logins"
    rows("UPDATE app.health_checks SET checked_at = now() - interval '4 minutes' RETURNING 1")
    assert boss("GET", "/health")["status"] == "unknown"  # old results are not shown as good


def test_public_health(browser):
    answer = browser.http.get("/healthz")
    assert (answer.status_code, answer.text) == (200, "up\n")


def test_headers_and_unknown_pages(browser):
    answer = browser.http.get("/api/v1/nothing")
    assert answer.status_code == 404
    assert answer.json()["how_to_fix"]
    assert answer.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in answer.headers["content-security-policy"]
    assert browser.http.post("/api/v1/auth/login", headers={"content-length": "9000000"}).status_code == 422


# ---------------------------------------------------------------- backup
def test_backup_and_restore(boss, server, tmp_path):
    (server / "web/1").mkdir(parents=True, exist_ok=True)
    (server / "web/1/key.pem").write_text("the web key")
    path = backup.create(tmp_path / "out", "a long backup password")
    assert path.stat().st_mode & 0o777 == 0o600
    content = path.read_bytes()
    assert b"the web key" not in content and b"mona@example.com" not in content
    assert list(path.parent.iterdir()) == [path]  # no readable leftovers
    key = (server / "master.key").read_bytes()
    boss("PATCH", "/me", name="Changed later")
    (server / "master.key").write_bytes(b"x" * 32)
    work = tmp_path / "work"
    work.mkdir()
    backup.unpack(path, "a long backup password", work)
    from easyradius.core.db import engine

    engine().dispose()
    backup.put_back(work)
    assert (server / "master.key").read_bytes() == key
    assert rows("SELECT name FROM app.admins") == [("Mona",)]
    Browser().sign_in("mona@example.com", PASSWORD)  # the rights of the web application are back, too
    with pytest.raises(Exception, match="permission denied"):
        rows("DELETE FROM app.audit_log")


def test_damaged_backups_are_noticed(tmp_path):
    source, target, work = tmp_path / "a", tmp_path / "b", tmp_path / "w"
    work.mkdir()
    source.write_bytes(b"x" * (backup.CHUNK * 2 + 5))
    backup.encrypt_file(source, target, "right")
    assert b"".join(backup._chunks(target, "right")) == source.read_bytes()
    whole = target.read_bytes()
    size = len(backup.MAGIC) + 16 + 4 + backup.CHUNK + 16
    cases = [
        (whole, "wrong"),
        (whole[:size], "right"),  # cut exactly after the first part
        (whole[:-1], "right"),
        (whole[:100] + b"?" + whole[101:], "right"),
        (b"something else", "right"),
    ]
    for content, password in cases:
        target.write_bytes(content)
        with pytest.raises(backup.BackupError):
            backup.unpack(target, password, work)


# ---------------------------------------------------------------- command line
def run(monkeypatch, capsys, *words: str) -> tuple[int, str]:
    monkeypatch.setattr("sys.argv", ["easyradius", *words])
    with pytest.raises(SystemExit) as end:
        cli.main()
    shown = capsys.readouterr()
    return end.value.code or 0, shown.out + shown.err


def test_reset_admin_password(boss, monkeypatch, capsys):
    one = Browser()
    for _ in range(5):
        one.sign_in("mona@example.com", "x", 401)
    code, text = run(monkeypatch, capsys, "reset-admin-password")
    assert code == 0
    new = re.search(r"\n  (\S+)\n", text)
    assert new
    boss("GET", "/me", 401)
    one.sign_in("mona@example.com", new[1])
    assert boss_log(one)[1] == "password.changed"
    assert run(monkeypatch, capsys, "reset-admin-password", "no@example.com")[0] == 1


def boss_log(one: Browser) -> list[str]:
    return [e["action"] for e in one("GET", "/audit-log")["items"]]


def test_unlock_and_setup_code(boss, monkeypatch, capsys):
    for _ in range(5):
        Browser().sign_in("mona@example.com", "x", 401)
    assert "can sign in again" in run(monkeypatch, capsys, "unlock-admin")[1]
    Browser().sign_in("mona@example.com")
    assert run(monkeypatch, capsys, "setup-code")[0] == 1  # no way around an existing admin


def test_command_before_setup(monkeypatch, capsys):
    code, text = run(monkeypatch, capsys, "reset-admin-password")
    assert code == 1
    assert "There is no admin yet" in text


def test_backup_command_needs_a_good_password(monkeypatch, capsys, tmp_path):
    file = tmp_path / "p"
    file.write_text("short")
    code, text = run(monkeypatch, capsys, "backup", "--folder", str(tmp_path), "--password-file", str(file))
    assert code == 1
    assert "at least 12" in text
    assert list(tmp_path.iterdir()) == [file]


def test_keys_are_never_replaced(server, monkeypatch, capsys):
    before = (server / "master.key").read_bytes()
    assert run(monkeypatch, capsys, "init-keys")[0] == 0
    assert (server / "master.key").read_bytes() == before


def test_strange_searches_find_nothing_but_never_crash(boss) -> None:
    assert boss("GET", "/audit-log?q=%00&action=%00")["items"]  # the same as an empty search
    boss("GET", f"/audit-log?cursor={2**63}", 422)


def test_a_web_server_that_starts_late_is_no_problem(boss, monkeypatch) -> None:
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from easyradius.core import health, webcert
    from easyradius.core.db import system_session

    now = datetime.now(UTC)
    answers = [None, SimpleNamespace(valid_from=now, valid_until=now + timedelta(days=90))]
    monkeypatch.setattr(webcert, "shown", lambda _name: answers.pop(0) if len(answers) > 1 else answers[0])
    monkeypatch.setattr(health, "PATIENCE", 5)
    with system_session() as db:
        assert health._certificate(db)[0] == "ok"
        monkeypatch.setattr(webcert, "shown", lambda _name: None)
        monkeypatch.setattr(health, "PATIENCE", 0)
        assert health._certificate(db) == ("problem", {"reason": "no_answer"})
