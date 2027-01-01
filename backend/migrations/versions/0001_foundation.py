"""Foundation: organizations, admins, settings, health and the job queue."""

from pathlib import Path

from alembic import op
from procrastinate.schema import SchemaManager

revision = "0001"
down_revision = None

SQL = Path(__file__).parent.parent / "sql" / "0001_foundation.sql"


def upgrade() -> None:
    connection = op.get_bind().connection.driver_connection
    assert connection is not None
    with connection.cursor() as cursor:
        cursor.execute(SQL.read_text(encoding="utf-8"))
        cursor.execute("CREATE SCHEMA jobs; SET LOCAL search_path = jobs, public")
        cursor.execute(SchemaManager.get_schema())
        cursor.execute(
            """
            REVOKE ALL ON SCHEMA jobs FROM PUBLIC;
            GRANT USAGE ON SCHEMA jobs TO er_app, er_backup;
            GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA jobs TO er_app;
            GRANT USAGE ON ALL SEQUENCES IN SCHEMA jobs TO er_app;
            GRANT SELECT ON ALL TABLES IN SCHEMA jobs TO er_backup;
            GRANT SELECT ON ALL SEQUENCES IN SCHEMA jobs TO er_backup;
            SET LOCAL search_path = public
            """
        )
