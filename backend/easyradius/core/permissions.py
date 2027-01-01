"""What each role may do. The database copy (role_permissions) is refreshed by every migration run."""

from sqlalchemy import Connection, text

ROLES = ("read_only", "helpdesk", "admin", "super_admin")
RANK = {role: rank for rank, role in enumerate(ROLES)}

_READ = {"dashboard.view"}
_ADMIN = _READ | {"audit.view"}
PERMISSIONS: dict[str, set[str]] = {
    "read_only": _READ,
    "helpdesk": _READ,
    "admin": _ADMIN,
    "super_admin": _ADMIN | {"settings.manage", "certificates.manage", "admins.manage", "system.manage"},
}


def store(connection: Connection) -> None:
    rows = [{"r": role, "p": p} for role, given in PERMISSIONS.items() for p in sorted(given)]
    connection.execute(text("DELETE FROM app.role_permissions"))
    connection.execute(text("INSERT INTO app.role_permissions (role_key, permission) VALUES (:r, :p)"), rows)
