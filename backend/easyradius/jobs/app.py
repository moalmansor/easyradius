"""The job queue. It lives inside PostgreSQL, so there is nothing else to install or back up."""

import base64
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import procrastinate
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ..core import access, commands, crypto, health, settings, webcert
from ..core.config import config
from ..core.db import system_session
from ..core.errors import AppError
from ..core.models import AdminSession, Message, OneTimeToken
from ..messaging import email

log = logging.getLogger("easyradius.jobs")


def _connection() -> dict[str, Any]:
    url = config().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    return {"conninfo": url, "kwargs": {"options": "-c search_path=jobs"}}


app = procrastinate.App(connector=procrastinate.PsycopgConnector(**_connection()))
_retry = procrastinate.RetryStrategy(max_attempts=5, exponential_wait=4)


def queue_email(db: Session, tenant: UUID | None, event: str, language: str, recipient: str, **values: str) -> None:
    """Written in the same transaction as the change that causes it: both happen, or neither.
    The values can hold a sign-in link, so they are encrypted while they wait."""
    message = Message(tenant_id=tenant, event=event, channel="email", recipient=recipient)
    db.add(message)
    db.flush()
    packed = json.dumps({"language": language, "values": values}).encode()
    sealed = base64.b64encode(crypto.encrypt(packed, f"job.email.{message.id}")).decode()
    db.execute(
        text(
            """SELECT jobs.procrastinate_defer_jobs_v2(ARRAY[ROW(
                 'messages', :task, 0, NULL, NULL, cast(:args AS jsonb), NULL, NULL
               )::jobs.procrastinate_job_to_defer_v2])"""
        ),
        {"task": "send_email", "args": json.dumps({"message_id": str(message.id), "sealed": sealed})},
    )


@app.task(name="send_email", queue="messages", retry=_retry)
def send_email(message_id: str, sealed: str) -> None:
    with system_session() as db:
        message = db.get(Message, UUID(message_id))
        if message is None or message.status == "sent":
            return
        found = email.provider(db, message.tenant_id)
        content = json.loads(crypto.decrypt(base64.b64decode(sealed), f"job.email.{message_id}"))
        try:
            if found is None:
                raise AppError("email_not_set_up")
            _row, sender, password = found
            letter = email.compose(message.event, content["language"], sender, message.recipient, **content["values"])
            email.send(sender, password, letter)
        except AppError as error:
            message.status, message.error = "failed", error.code
            db.commit()
            log.warning("email %s was not sent: %s", message_id, error.code)
            if error.code == "email_server_unreachable":
                raise  # worth another try
            return
        message.status, message.error, message.sent_at = "sent", None, datetime.now(UTC)


@app.task(name="send_command", queue="commands")
def send_command(command_id: str) -> None:
    """To a router: disconnect, or another speed. Asked for by radius.command in the database."""
    with system_session() as db:
        commands.run_waiting(db, UUID(command_id))


@app.periodic(cron="* * * * *")
@app.task(name="check_connections", queue="system", queueing_lock="check_connections")
def check_connections(timestamp: int) -> None:
    """Ends connections whose time is over, and brings back the normal speed when a new period starts."""
    with system_session() as db:
        db.execute(text("SELECT radius.close_silent()"))
        db.execute(text("SELECT radius.check_connections()"))


@app.periodic(cron="* * * * *")
@app.task(name="check_health", queue="system", queueing_lock="check_health")
def check_health(timestamp: int) -> None:
    with system_session() as db:
        health.run_all(db)
    try:
        access.sync_devices()
        with system_session() as db:
            access.read_device_problems(db)
    except AppError as error:
        log.warning("the list of routers was not checked: %s", error.technical or error.code)


@app.periodic(cron="17 3 * * *")
@app.task(name="nightly", queue="system", queueing_lock="nightly")
def nightly(timestamp: int) -> None:
    with system_session() as db:
        db.execute(select(func.app.ensure_partitions(3)))
        now = datetime.now(UTC)
        db.execute(text("SELECT radius.tidy()"))
        access.purge_deleted(db)
        db.execute(delete(AdminSession).where(AdminSession.expires_at < now))
        db.execute(delete(OneTimeToken).where(OneTimeToken.expires_at < now - timedelta(days=7)))
        db.execute(
            text(
                "DELETE FROM jobs.procrastinate_jobs WHERE status IN ('succeeded', 'failed', 'cancelled')"
                " AND id < coalesce((SELECT max(id) FROM jobs.procrastinate_jobs), 0) - 5000"
            )
        )
        chosen = settings.load(db, "web_certificate", settings.WebCertificate) or settings.WebCertificate()
        certificate = webcert.shown(chosen.name)
        if chosen.mode == "self_signed" and certificate and certificate.valid_until - now < webcert.RENEW_BEFORE:
            webcert.use_self_signed(db, chosen.name)
            log.info("the self-made web certificate was renewed")
