"""The `easyradius` command: for emergencies, and for the installer."""

import argparse
import getpass
import os
import secrets
import subprocess
import sys
import tempfile
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path

from sqlalchemy import delete, select, text

from . import backup
from .core import access, audit, configure, crypto, health, helper, passwords, settings, system, webcert
from .core.config import config
from .core.db import engine, system_session
from .core.errors import AppError
from .core.models import Admin, AdminSession, RecoveryCode
from .radius.interface import Applied, ApplyResult

BACKUPS = Path("/var/backups/easyradius")
NAMES = {
    "logins": "Logins work",
    "services": "Services",
    "database": "Database",
    "web_certificate": "Web page certificate",
    "disk": "Disk space",
    "clock": "Date and time",
    "freeradius_version": "FreeRADIUS version",
}
SIGNS = {"ok": "OK", "warning": "ATTENTION", "problem": "PROBLEM", "unknown": "not checked"}


class Stop(Exception):
    """Ends the command with a plain sentence."""


def _explain(key: str, detail: dict[str, object]) -> str:
    if key == "services" and detail.get("stopped"):
        names = " ".join(detail["stopped"])  # type: ignore[arg-type]
        return f"Not running: {names}. Try: systemctl restart {names}"
    if key == "logins" and detail.get("reason"):
        return "FreeRADIUS does not answer. Try: easyradius config apply" if detail["reason"] == "no_answer" else (
            "FreeRADIUS answers, but refuses the test login. Try: easyradius config apply"
        )  # fmt: skip
    if key == "disk" and "percent" in detail:
        return f"{detail['percent']}% used"
    if key == "web_certificate":
        if detail.get("reason"):
            return "The web page does not answer. Try: systemctl restart caddy"
        return f"valid until {str(detail.get('valid_until', '?'))[:10]}"
    if key == "clock" and detail == {}:
        return ""
    return str(detail.get("version") or detail.get("technical") or "")


def status(_args: argparse.Namespace) -> int:
    with system_session() as db:
        found = health.run_all(db)
    print(f"EasyRADIUS {version('easyradius')}\n")
    for key, name in NAMES.items():
        state, detail = found[key]
        print(f"  {name:<24} {SIGNS[state]:<12} {_explain(key, detail)}".rstrip())
    bad = any(state == "problem" for state, _ in found.values())
    print("\nThere is a problem. The lines above say what to do." if bad else "\nEverything important works.")
    return 1 if bad else 0


def _choose_admin(email: str | None) -> str:
    with system_session() as db:
        admins = list(db.scalars(select(Admin).order_by(Admin.created_at)))
        if not admins:
            raise Stop(
                "There is no admin yet. Open the web page to create the first one, or run: easyradius setup-code"
            )
        if email:
            if not any(a.email.casefold() == email.casefold() for a in admins):
                raise Stop(f"There is no admin with the email {email}. Admins: {', '.join(a.email for a in admins)}")
            return email
        if len(admins) == 1:
            return admins[0].email
        raise Stop("Say which admin: easyradius reset-admin-password EMAIL\n  " + "\n  ".join(a.email for a in admins))


def reset_admin_password(args: argparse.Namespace) -> int:
    email = _choose_admin(args.email)
    password = crypto.readable_code(4, 5)
    with system_session() as db:
        admin = db.scalars(select(Admin).where(Admin.email == email)).one()
        admin.password_hash = passwords.hash_password(password)
        admin.failed_logins, admin.locked_until, admin.disabled_at = 0, None, None
        if args.two_factor_off:
            admin.totp_enabled_at = admin.totp_secret_enc = admin.totp_last_step = None
            db.execute(delete(RecoveryCode).where(RecoveryCode.admin_id == admin.id))
        db.execute(delete(AdminSession).where(AdminSession.admin_id == admin.id))
        audit.record(db, audit.CLI, admin.tenant_id, "password.changed", "admin", admin.id, admin.name)
        two_factor = admin.totp_enabled_at is not None
    print(f"New password for {email}:\n\n  {password}\n\nSign in with it, then change it under My account.")
    if two_factor:
        print("The 6-digit code is still needed. If the phone is lost, add: --two-factor-off")
    return 0


def unlock_admin(args: argparse.Namespace) -> int:
    with system_session() as db:
        admin = db.scalar(select(Admin).where(Admin.email == _choose_admin(args.email)))
        if admin:
            admin.failed_logins, admin.locked_until = 0, None
            audit.record(db, audit.CLI, admin.tenant_id, "admin.unlocked", "admin", admin.id, admin.name)
            print(f"{admin.email} can sign in again.")
    return 0


def setup_code(_args: argparse.Namespace) -> int:
    with system_session() as db:
        if db.scalar(select(Admin.id).limit(1)):
            raise Stop("There is an admin already. To change a password: easyradius reset-admin-password")
        print(system.new_setup_code(db))
    return 0


def _password(args: argparse.Namespace, *, twice: bool) -> str:
    if args.password_file:
        found = Path(args.password_file).read_text(encoding="utf-8").strip()
    elif sys.stdin.isatty():
        print("The backup is encrypted. Without this password nobody can open it, not even you.") if twice else None
        found = getpass.getpass("Backup password: ")
        if twice and found != getpass.getpass("Type it again: "):
            raise Stop("The two passwords are different. Nothing was saved.")
    else:
        raise Stop("Nobody is there to type a password. Use --password-file FILE.")
    if twice and len(found) < passwords.MIN_LENGTH:
        raise Stop(f"Please use at least {passwords.MIN_LENGTH} characters.")
    return found


def make_backup(args: argparse.Namespace) -> int:
    password = _password(args, twice=True)
    path = backup.create(Path(args.folder), password)
    with system_session() as db:
        audit.record(db, audit.CLI, system.main_tenant(db).id, "backup.created", "backup", None, path.name)
    print(f"Backup saved: {path} ({path.stat().st_size / 1_000_000:.1f} MB)\nCopy it to another place, too.")
    return 0


def restore(args: argparse.Namespace) -> int:
    source = Path(args.file)
    if not source.is_file():
        raise Stop(f"The file {source} does not exist.")
    password = _password(args, twice=False)
    with tempfile.TemporaryDirectory(dir="/var/tmp") as name:
        work = Path(name)
        about = backup.unpack(source, password, work)
        print(f"Backup of version {about['version']}, made {about['made_at'][:16].replace('T', ' ')} UTC.")
        if not args.yes:
            print("Everything on this server is replaced by this backup.")
            if input("Type RESTORE to go on: ") != "RESTORE":
                raise Stop("Nothing was changed.")
        engine().dispose()
        _services("stop")
        try:
            backup.put_back(work)
            migrate(args)
            _count_on(helper.ask("service_status").get("active_config"))
        finally:
            _services("start")
    crypto._master_key.cache_clear()
    with system_session() as db:
        audit.record(db, audit.CLI, system.main_tenant(db).id, "backup.restored", "backup", None, source.name)
        applied = configure.apply(db, "after a restore", force=True)
    _report(applied)
    access.sync_devices()
    print("The backup is restored.")
    return 0


def _count_on(active: str | None) -> None:
    """The backup knows fewer configuration versions than this server has used. Their numbers must not come again."""
    from sqlalchemy import create_engine

    query = text(
        "SELECT setval(pg_get_serial_sequence('app.config_versions', 'id'),"
        " greatest((SELECT max(id) FROM app.config_versions), :active, 1))"
    )
    with create_engine(config().owner_database_url).begin() as connection:
        connection.execute(query, {"active": int(active or 0)})


def _services(action: str) -> None:
    if not config().in_docker:
        subprocess.run(  # noqa: S603
            ["systemctl", action, "easyradius-api", "easyradius-worker"],  # noqa: S607
            check=False,
        )


def _report(applied: Applied) -> None:
    if applied.result is not ApplyResult.ACTIVE:
        words = {
            ApplyResult.REJECTED: "FreeRADIUS did not accept the configuration. Nothing was changed.",
            ApplyResult.ROLLED_BACK: "FreeRADIUS did not work with the new configuration. The old one is back.",
            ApplyResult.FAILED: "FreeRADIUS did not start with its first configuration.",
        }
        raise Stop(f"{words[applied.result]}\n\n{applied.output}")


def config_test(_args: argparse.Namespace) -> int:
    with system_session() as db:
        applied = configure.test(db)
    _report(applied)
    print("The configuration is fine.")
    return 0


def config_apply(args: argparse.Namespace) -> int:
    with system_session() as db:
        applied = configure.apply(db, "command line", force=args.force)
    _report(applied)
    access.sync_devices()
    print("The configuration is active, and a test login works.")
    return 0


def config_rollback(args: argparse.Namespace) -> int:
    with system_session() as db:
        applied = configure.restore(db, args.version, "back to an earlier version")
        if applied.result is ApplyResult.ACTIVE:
            audit.record(db, audit.CLI, system.main_tenant(db).id, "config.rollback", "config", args.version)
    _report(applied)
    access.sync_devices()
    print("The earlier configuration is active again, and a test login works.")
    return 0


def migrate(_args: argparse.Namespace) -> int:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    from .core import permissions

    folder = Path(os.environ.get("ER_MIGRATIONS", Path(__file__).parent.parent / "migrations"))
    command.upgrade(Config(str(folder / "alembic.ini")), "head")
    with create_engine(config().owner_database_url).begin() as connection:
        permissions.store(connection)
    with system_session() as db:
        for problem in access.load_brands(db):
            print(f"One of your own brands was left out. {problem}", file=sys.stderr)
    return 0


def web_certificate(args: argparse.Namespace) -> int:
    with system_session() as db:
        chosen = settings.load(db, "web_certificate", settings.WebCertificate)
        if chosen and not args.force:
            print("The web page has a certificate already.")
            return 0
        webcert.use_self_signed(db, chosen.name if chosen else None)
    print("A new self-made certificate is active.")
    return 0


def init_keys(_args: argparse.Namespace) -> int:
    """Used by the installer. An existing key is never replaced: all stored secrets depend on it."""
    path = config().master_key_file
    if not path.exists():
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640), "wb") as file:
            file.write(secrets.token_bytes(32))
    return 0


def _logs(args: argparse.Namespace) -> int:
    units = ["easyradius-api", "easyradius-worker", "easyradius-agent", "freeradius", "caddy"]
    command = ["journalctl", "--no-pager", "-n", str(args.lines), *(f"--unit={u}" for u in units)]
    return subprocess.run(command, check=False).returncode  # noqa: S603


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="easyradius", description="Help for your EasyRADIUS server.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name: str, action: Callable[[argparse.Namespace], int], text: str | None) -> argparse.ArgumentParser:
        found = commands.add_parser(name, help=text, description=text) if text else commands.add_parser(name)
        found.set_defaults(action=action)
        return found

    add("status", status, "check that everything works")
    reset = add("reset-admin-password", reset_admin_password, "make a new password for an admin")
    reset.add_argument("email", nargs="?")
    reset.add_argument("--two-factor-off", action="store_true", help="also turn off the 6-digit code")
    add("unlock-admin", unlock_admin, "end the waiting time after wrong passwords").add_argument("email", nargs="?")
    save = add("backup", make_backup, "save everything in one encrypted file")
    save.add_argument("--folder", default=str(BACKUPS))
    load = add("restore", restore, "bring back a backup")
    load.add_argument("file")
    load.add_argument("--yes", action="store_true", help="do not ask")
    for each in (save, load):
        each.add_argument("--password-file", help="read the backup password from this file")
    add("setup-code", setup_code, "make a new code for the first setup")
    add("logs", _logs, "show the newest log lines").add_argument("-n", "--lines", type=int, default=100)
    configs = commands.add_parser("config", help="test, apply or roll back the FreeRADIUS configuration")
    parts = configs.add_subparsers(dest="part", required=True, metavar="ACTION")
    parts.add_parser("test", help="test without changing anything").set_defaults(action=config_test)
    use = parts.add_parser("apply", help="build, test and use the configuration")
    use.add_argument("--force", action="store_true", help="also when nothing changed")
    use.set_defaults(action=config_apply)
    back = parts.add_parser("rollback", help="go back to an earlier version")
    back.add_argument("version", type=int, nargs="?")
    back.set_defaults(action=config_rollback)
    add("migrate", migrate, "update the tables of the database (the installer does this)")
    add("init-keys", init_keys, "create the main key (the installer does this)")
    renew = add("web-certificate", web_certificate, "make a new self-made certificate for the web page")
    renew.add_argument("--force", action="store_true", help="replace the certificate that is used now")
    add("version", lambda _a: print(version("easyradius")) or 0, "show the version")
    return parser


def main() -> None:
    args = _parser().parse_args()
    try:
        code = args.action(args)
    except (Stop, backup.BackupError) as error:
        print(error, file=sys.stderr)
        code = 1
    except AppError as error:
        body = error.body("en", "-")
        print(f"{body['title']} {body['how_to_fix']}", file=sys.stderr)
        if error.technical:
            print(f"Details: {error.technical}", file=sys.stderr)
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    main()
