"""Email over SMTP, with errors that a person can act on."""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Annotated, Any, Literal
from uuid import UUID

from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import crypto, i18n
from ..core.errors import AppError
from ..core.models import MessageProvider

EVENTS = ("test", "reset", "invite")
_pages = Environment(loader=PackageLoader("easyradius.messaging"), autoescape=True, undefined=StrictUndefined)


class SmtpSettings(BaseModel):
    host: Annotated[str, Field(min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.:-]+$")]
    port: Annotated[int, Field(ge=1, le=65535)] = 587
    security: Literal["starttls", "tls", "none"] = "starttls"
    username: Annotated[str, Field(max_length=254)] = ""
    from_address: EmailStr
    from_name: Annotated[str, Field(max_length=100, pattern=r"^[^\r\n]*$")] = "EasyRADIUS"


def bound(row_id: UUID) -> str:
    return f"message_providers.credentials_enc.{row_id}"


def provider(db: Session, tenant: UUID | None) -> tuple[MessageProvider, SmtpSettings, str] | None:
    row = db.scalar(
        select(MessageProvider).where(
            MessageProvider.tenant_id == tenant, MessageProvider.channel == "email", MessageProvider.enabled
        )
    )
    if row is None:
        return None
    password = crypto.decrypt(row.credentials_enc, bound(row.id)).decode() if row.credentials_enc else ""
    return row, SmtpSettings.model_validate(row.config), password


def compose(event: str, language: str, sender: SmtpSettings, to: str, **values: Any) -> EmailMessage:
    def say(key: str) -> str:
        return i18n.text(language, "emails", f"{event}.{key}", **values)

    link = values.get("link")
    return write(language, sender, to, say("subject"), say("body"), say("end"), link, say("button") if link else None)


def write(
    language: str, sender: SmtpSettings, to: str, subject: str, body: str, end: str = "", link: str | None = None,
    button: str | None = None,
) -> EmailMessage:  # fmt: skip
    message = EmailMessage()
    message["Subject"] = " ".join(subject.split())
    message["From"] = formataddr((sender.from_name, sender.from_address))
    message["To"] = to
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain=sender.from_address.rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"
    message["Content-Language"] = language
    message.set_content("\n\n".join(part for part in (body, link, end) if part) + "\n")
    page = _pages.get_template("email.html.j2").render(
        language=language,
        direction="rtl" if language == "ar" else "ltr",
        title=subject,
        body=body,
        end=end,
        link=link,
        button=button,
    )
    message.add_alternative(page, subtype="html")
    return message


def send(settings: SmtpSettings, password: str, message: EmailMessage) -> None:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        if settings.security == "tls":
            server: smtplib.SMTP = smtplib.SMTP_SSL(settings.host, settings.port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(settings.host, settings.port, timeout=15)
        with server:
            if settings.security == "starttls":
                server.starttls(context=context)
            if settings.username:
                server.login(settings.username, password)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise AppError("email_sign_in_refused", field="password", technical=str(error)) from error
    except smtplib.SMTPNotSupportedError as error:
        raise AppError("email_no_encryption", field="security", technical=str(error)) from error
    except ssl.SSLCertVerificationError as error:
        raise AppError("email_certificate", field="host", technical=str(error)) from error
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as error:
        raise AppError("email_address_refused", field="from_address", technical=str(error)) from error
    except (OSError, smtplib.SMTPException) as error:
        raise AppError("email_server_unreachable", field="host", technical=str(error)) from error
