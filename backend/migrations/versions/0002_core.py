"""Plans, brands, network devices, users, vouchers and the login functions."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"

SQL = Path(__file__).parent.parent / "sql"


def upgrade() -> None:
    connection = op.get_bind().connection.driver_connection
    assert connection is not None
    with connection.cursor() as cursor:
        for name in ("0002_core.sql", "0002_login.sql"):
            cursor.execute((SQL / name).read_text(encoding="utf-8"))
        cursor.execute("SET LOCAL search_path = public")
