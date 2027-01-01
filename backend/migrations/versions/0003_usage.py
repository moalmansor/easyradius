"""Counting of data and time, allowances, special days, commands to routers, messages and reports."""

from pathlib import Path

from alembic import op

revision = "0003"
down_revision = "0002"

SQL = Path(__file__).parent.parent / "sql"


def upgrade() -> None:
    connection = op.get_bind().connection.driver_connection
    assert connection is not None
    with connection.cursor() as cursor:
        for name in ("0003_usage.sql", "0003_login.sql"):
            cursor.execute((SQL / name).read_text(encoding="utf-8"))
        cursor.execute("SET LOCAL search_path = public")
