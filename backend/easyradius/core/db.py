"""Database access. Every session belongs to one organization, or says openly that it does not."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from uuid import UUID

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .config import config


@cache
def engine() -> Engine:
    return create_engine(
        config().database_url,
        pool_size=10,
        max_overflow=10,
        pool_pre_ping=True,
        connect_args={
            "options": "-c search_path=app,jobs,public -c statement_timeout=30000",
            "connect_timeout": 5,
        },
    )


@cache
def _maker() -> sessionmaker[Session]:
    return sessionmaker(engine(), expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _set_scope(session: Session, _transaction: object, connection: object) -> None:
    """Row-Level Security reads these two values, so they are set again in every transaction."""
    if "scope" in session.info:
        tenant, system = session.info["scope"]
        connection.execute(  # type: ignore[attr-defined]
            text("SELECT set_config('app.tenant_id', :tenant, true), set_config('app.system', :system, true)"),
            {"tenant": str(tenant or ""), "system": "on" if system else "off"},
        )


def _open(tenant: UUID | None, system: bool) -> Iterator[Session]:
    with _maker()() as session:
        session.info["scope"] = (tenant, system)
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


@contextmanager
def tenant_session(tenant: UUID) -> Iterator[Session]:
    yield from _open(tenant, False)


@contextmanager
def system_session() -> Iterator[Session]:
    """Only for sign-in, background jobs and the command line."""
    yield from _open(None, True)
