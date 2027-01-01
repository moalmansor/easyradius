"""Text messages through a provider on the internet: Twilio, Unifonic, Vonage, or another one with a web address."""

import base64
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from ipaddress import ip_address
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import crypto
from ..core.errors import AppError
from ..core.models import MessageProvider
from .email import bound

Kind = Literal["twilio", "unifonic", "vonage", "other"]
_LINE = r"^[^\x00-\x1f\x7f]*$"


class SmsSettings(BaseModel):
    """`account`: the public half of the key. The secret half is stored encrypted, apart from this."""

    provider: Kind
    account: Annotated[str, Field(max_length=200, pattern=r"^[A-Za-z0-9_.@-]*$")] = ""
    sender: Annotated[str, Field(max_length=20, pattern=r"^[+A-Za-z0-9 ]*$")] = ""
    country_code: Annotated[str, Field(pattern=r"^[1-9]\d{0,3}$")] | None = None
    # Only for "other":
    url: Annotated[str, Field(max_length=500, pattern=r"^https://[A-Za-z0-9.-]+(:\d{1,5})?(/[^\s]*)?$")] | None = None
    to_field: Annotated[str, Field(max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")] = "to"
    text_field: Annotated[str, Field(max_length=50, pattern=r"^[A-Za-z0-9_.-]+$")] = "text"
    sender_field: Annotated[str, Field(max_length=50, pattern=r"^[A-Za-z0-9_.-]*$")] = "from"
    body: Literal["json", "form"] = "json"

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.provider == "other" and not self.url:
            raise ValueError("url_needed")
        if self.provider in ("twilio", "vonage") and not self.account:
            raise ValueError("account_needed")
        return self


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The secret must reach only the address that was chosen."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def number(phone: str | None, country_code: str | None) -> str | None:
    """+9647701234567, also from 00964 770 123 4567 or 0770 123 4567. None when it can't be one."""
    digits = "".join(str(int(c)) if c.isdecimal() else c for c in phone or "")
    digits = re.sub(r"[\s()./\-\u200e\u200f]", "", digits)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    elif digits.startswith("0") and country_code:
        digits = f"+{country_code}{digits[1:]}"
    return digits if re.fullmatch(r"\+[1-9]\d{7,14}", digits) else None


def provider(db: Session, tenant: UUID) -> tuple[MessageProvider, SmsSettings, str] | None:
    row = db.scalar(
        select(MessageProvider).where(
            MessageProvider.tenant_id == tenant, MessageProvider.channel == "sms", MessageProvider.enabled
        )
    )
    if row is None:
        return None
    secret = crypto.decrypt(row.credentials_enc, bound(row.id)).decode() if row.credentials_enc else ""
    return row, SmsSettings.model_validate(row.config), secret


def _request(chosen: SmsSettings, secret: str, to: str, text: str) -> tuple[str, dict[str, str], str, str | None]:
    """Address, fields, kind of body, and the Authorization header."""
    match chosen.provider:
        case "twilio":
            key = base64.b64encode(f"{chosen.account}:{secret}".encode()).decode()
            url = f"https://api.twilio.com/2010-04-01/Accounts/{urllib.parse.quote(chosen.account)}/Messages.json"
            return url, {"To": to, "From": chosen.sender, "Body": text}, "form", f"Basic {key}"
        case "unifonic":
            fields = {"AppSid": secret, "Recipient": to.lstrip("+"), "Body": text}
            if chosen.sender:
                fields["SenderID"] = chosen.sender
            return "https://el.cloud.unifonic.com/rest/SMS/messages", fields, "form", None
        case "vonage":
            fields = {
                "api_key": chosen.account,
                "api_secret": secret,
                "to": to.lstrip("+"),
                "from": chosen.sender,
                "text": text,
            }
            return "https://rest.nexmo.com/sms/json", {**fields, "type": "unicode"}, "form", None
    assert chosen.url  # checked by SmsSettings
    fields = {chosen.to_field: to, chosen.text_field: text}
    if chosen.sender and chosen.sender_field:
        fields[chosen.sender_field] = chosen.sender
    return chosen.url, fields, chosen.body, f"Bearer {secret}" if secret else None


def _not_this_server(url: str) -> None:
    host = urllib.parse.urlsplit(url).hostname or ""
    try:
        address = ip_address(host)
    except ValueError:
        wrong = host == "localhost" or host.endswith(".localhost")
    else:
        wrong = address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast
    if wrong:
        raise AppError("sms_address", field="url")


def _open(request: urllib.request.Request) -> tuple[int, bytes]:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _NoRedirect())
    try:
        with opener.open(request, timeout=15) as answer:
            return answer.status, answer.read(20_000)
    except urllib.error.HTTPError as error:
        return error.code, error.read(20_000)


def send(chosen: SmsSettings, secret: str, to: str, text: str) -> None:
    """Raises an error that a person can act on. The technical part never holds the secret."""
    url, fields, form, authorization = _request(chosen, secret, to, text)
    _not_this_server(url)
    headers = {"User-Agent": "EasyRADIUS", "Accept": "application/json"}
    if form == "json":
        body, headers["Content-Type"] = json.dumps(fields).encode(), "application/json"
    else:
        body, headers["Content-Type"] = urllib.parse.urlencode(fields).encode(), "application/x-www-form-urlencoded"
    if authorization:
        headers["Authorization"] = authorization
    try:
        status, answer = _open(urllib.request.Request(url, body, headers, method="POST"))  # noqa: S310 - https only
    except (OSError, ValueError) as error:
        raise AppError("sms_unreachable", field="provider", technical=type(error).__name__) from error
    said = answer.decode("utf-8", "replace")
    if secret:
        said = said.replace(secret, "•••")
    if status in (401, 403):
        raise AppError("sms_sign_in_refused", field="secret", technical=f"{status} {said[:300]}")
    if status == 429 or status >= 500:
        raise AppError("sms_unreachable", field="provider", technical=f"{status} {said[:300]}")
    if status >= 300 or not _taken(chosen.provider, answer):
        raise AppError("sms_refused", field="sender", technical=f"{status} {said[:300]}")


def _taken(kind: Kind, answer: bytes) -> bool:
    """Some providers say "200 OK" and write the refusal into the answer."""
    try:
        said = json.loads(answer)
    except ValueError:
        return kind in ("other", "twilio")
    if kind == "vonage":
        return all(str(m.get("status")) == "0" for m in said.get("messages", [{}]))
    if kind == "unifonic":
        return str(said.get("success")).lower() == "true"
    return True
