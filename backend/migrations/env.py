"""Alembic entry point. Migrations run as the owner of the database, never as the web application."""

from alembic import context
from sqlalchemy import create_engine, text

from easyradius.core.config import config


def run() -> None:
    engine = create_engine(config().owner_database_url)
    with engine.connect() as connection:
        connection.execute(text("CREATE SCHEMA IF NOT EXISTS app"))
        connection.commit()
        context.configure(connection=connection, version_table_schema="app")
        with context.begin_transaction():
            context.run_migrations()


run()
