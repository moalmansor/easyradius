"""What each role may do. The database copy (role_permissions) is refreshed by every migration run."""

from sqlalchemy import Connection, text

ROLES = ("read_only", "helpdesk", "admin", "super_admin")
RANK = {role: rank for rank, role in enumerate(ROLES)}

_READ = {"dashboard.view", "users.view", "plans.view", "devices.view", "sessions.view", "reports.view"}
_HELP = _READ | {"users.support", "vouchers.create", "tools.use", "sessions.control"}
_ADMIN = _HELP | {
    "users.manage",
    "plans.manage",
    "devices.manage",
    "sites.manage",
    "audit.view",
    "reports.schedule",
    "messages.manage",
}
PERMISSIONS: dict[str, set[str]] = {
    "read_only": _READ,
    "helpdesk": _HELP,
    "admin": _ADMIN,
    "super_admin": _ADMIN | {"settings.manage", "certificates.manage", "admins.manage", "system.manage"},
}


def store(connection: Connection) -> None:
    rows = [{"r": role, "p": p} for role, given in PERMISSIONS.items() for p in sorted(given)]
    connection.execute(text("DELETE FROM app.role_permissions"))
    connection.execute(text("INSERT INTO app.role_permissions (role_key, permission) VALUES (:r, :p)"), rows)
