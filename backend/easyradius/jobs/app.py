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

from ..core import access, commands, crypto, files, health, i18n, reports, settings, webcert
from ..core.config import config
from ..core.db import system_session
from ..core.errors import AppError
from ..core.models import AdminSession, Message, OneTimeToken, ScheduledReport, Tenant
from ..messaging import email, notices, sms

log = logging.getLogger("easyradius.jobs")


def _connection() -> dict[str, Any]:
    url = config().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    return {"conninfo": url, "kwargs": {"options": "-c search_path=jobs"}}


app = procrastinate.App(connector=procrastinate.PsycopgConnector(**_connection()))
_retry = procrastinate.RetryStrategy(max_attempts=5, exponential_wait=4)


def _queue(db: Session, task: str, args: dict[str, Any]) -> None:
    """In the same transaction as the change that causes it: both happen, or neither."""
    db.execute(
        text(
            """SELECT jobs.procrastinate_defer_jobs_v2(ARRAY[ROW(
                 'messages', :task, 0, NULL, NULL, cast(:args AS jsonb), NULL, NULL
               )::jobs.procrastinate_job_to_defer_v2])"""
        ),
        {"task": task, "args": json.dumps(args)},
    )


def queue_email(db: Session, tenant: UUID | None, event: str, language: str, recipient: str, **values: str) -> None:
    """Written in the same transaction as the change that causes it: both happen, or neither.
    The values can hold a sign-in link, so they are encrypted while they wait."""
    message = Message(tenant_id=tenant, event=event, channel="email", recipient=recipient)
    db.add(message)
    db.flush()
    packed = json.dumps({"language": language, "values": values}).encode()
    sealed = base64.b64encode(crypto.encrypt(packed, f"job.email.{message.id}")).decode()
    _queue(db, "send_email", {"message_id": str(message.id), "sealed": sealed})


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


def queue_notice(db: Session, message_id: UUID, language: str, values: dict[str, str]) -> None:
    """A message to a user. Its text is put together when it is sent."""
    _queue(db, "send_notice", {"message_id": str(message_id), "language": language, "values": values})


@app.task(name="send_notice", queue="messages", retry=_retry)
def send_notice(message_id: str, language: str, values: dict[str, str]) -> None:
    with system_session() as db:
        message = db.get(Message, UUID(message_id))
        if message is None or message.status == "sent" or message.tenant_id is None:
            return
        subject, body = notices.template(db, message.tenant_id, message.event, message.channel, language)  # type: ignore[arg-type]
        body = notices.fill(body, values)
        try:
            if message.channel == "email":
                found = email.provider(db, message.tenant_id)
                if found is None:
                    raise AppError("email_not_set_up")
                _row, sender, password = found
                title = notices.fill(subject or "", values)
                email.send(sender, password, email.write(language, sender, message.recipient, title, body))
            else:
                service = sms.provider(db, message.tenant_id)
                if service is None:
                    raise AppError("sms_not_set_up")
                _row, chosen, secret = service
                to = sms.number(message.recipient, chosen.country_code)
                if to is None:
                    raise AppError("phone_wrong")
                sms.send(chosen, secret, to, body)
        except AppError as error:
            message.status, message.error = "failed", error.code
            db.commit()
            log.warning("message %s was not sent: %s", message_id, error.code)
            if error.code in ("email_server_unreachable", "sms_unreachable"):
                raise  # worth another try
            return
        message.status, message.error, message.sent_at = "sent", None, datetime.now(UTC)


@app.periodic(cron="*/5 * * * *")
@app.task(name="user_messages", queue="system", queueing_lock="user_messages")
def user_messages(timestamp: int) -> None:
    """80% and 100% of the allowance, and accounts that end soon."""
    with system_session() as db:
        notices.look(db)


@app.periodic(cron="*/5 * * * *")
@app.task(name="due_reports", queue="system", queueing_lock="due_reports")
def due_reports(timestamp: int) -> None:
    now = datetime.now(UTC)
    with system_session() as db:
        due = db.scalars(
            select(ScheduledReport)
            .where(ScheduledReport.enabled, ScheduledReport.next_run_at <= now)
            .with_for_update(skip_locked=True)
        )
        for row in due:
            zone = db.get_one(Tenant, row.tenant_id).time_zone
            at = row.send_time
            row.next_run_at = reports.next_run(now, zone, row.frequency, row.send_on, at.hour, at.minute)
            _queue(db, "send_report", {"report_id": str(row.id)})


@app.task(name="send_report", queue="messages", retry=_retry)
def send_report(report_id: str) -> None:
    with system_session() as db:
        row = db.get(ScheduledReport, UUID(report_id))
        if row is None or not row.enabled:
            return
        tenant = db.get_one(Tenant, row.tenant_id)
        found = email.provider(db, tenant.id)
        filters = reports.filters_of(row.filters, row.frequency, reports.today(tenant))
        logo = files.logo(db, tenant) if row.format == "pdf" else None
        content, name = reports.make_file(
            db, tenant, row.report_key, filters, row.format, row.language, logo  # type: ignore[arg-type]
        )  # fmt: skip
        title = i18n.text(row.language, "reports", f"title.{row.report_key}")
        period = i18n.text(row.language, "reports", "period", **reports.span(filters))
        end = i18n.text(row.language, "reports", "email_end")
        for recipient in row.recipients:
            message = Message(tenant_id=tenant.id, event="report", channel="email", recipient=recipient)
            db.add(message)
            try:
                if found is None:
                    raise AppError("email_not_set_up")
                _row, sender, password = found
                letter = email.write(row.language, sender, recipient, f"{title} · {tenant.name}", period, end)
                kind, _, rest = reports.MEDIA[row.format].partition(";")[0].partition("/")
                letter.add_attachment(content, maintype=kind, subtype=rest, filename=name)
                email.send(sender, password, letter)
                message.status, message.sent_at = "sent", datetime.now(UTC)
                row.last_sent_at = message.sent_at
            except AppError as error:
                message.status, message.error = "failed", error.code
                log.warning("report %s was not sent: %s", report_id, error.code)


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
