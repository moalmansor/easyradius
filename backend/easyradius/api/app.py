"""The web application."""

import logging
from collections.abc import Awaitable, Callable
from importlib.metadata import version
from secrets import token_hex
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from ..core import settings, system
from ..core.db import engine, system_session
from ..core.errors import AppError
from . import (
    admins,
    auth,
    calendar,
    devices,
    imports,
    me,
    messages,
    overview,
    plans,
    reports,
    sessions,
    tools,
    users,
    vouchers,
)
from . import settings as settings_api
from .deps import language

log = logging.getLogger("easyradius.api")
MAX_BODY = 5_000_000
# A rule about more than one field belongs to this field.
WHOLE = {
    "ends_before_start": "last_day", "hours_needed": "start_time", "speed_or_normal": "down_kbps", "nothing": "bytes",
    "weekday": "send_on", "url_needed": "url", "account_needed": "account",
}  # fmt: skip
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}

app = FastAPI(
    title="EasyRADIUS",
    version=version("easyradius"),
    license_info={"name": "GPL-2.0-or-later"},
    openapi_url="/api/v1/openapi.json",
    docs_url=None,  # the page of FastAPI loads programs from other websites
    redoc_url=None,
)
PARTS = (
    auth,
    me,
    admins,
    settings_api,
    overview,
    imports,
    sessions,
    users,
    plans,
    calendar,
    vouchers,
    devices,
    reports,
    messages,
    tools,
)
for part in PARTS:
    app.include_router(part.router, prefix="/api/v1")


def _answer(request: Request, error: AppError) -> JSONResponse:
    body = error.body(language(request), getattr(request.state, "id", "-"))
    headers = {"Retry-After": "60"} if error.status == 429 else None
    return JSONResponse(body, error.status, headers=headers, media_type="application/problem+json")


@app.exception_handler(AppError)
def _known(request: Request, error: AppError) -> JSONResponse:
    return _answer(request, error)


@app.exception_handler(HTTPException)
def _http(request: Request, error: HTTPException) -> JSONResponse:
    return _answer(request, AppError("not_found" if error.status_code in {404, 405} else "invalid"))


@app.exception_handler(RequestValidationError)
def _invalid(request: Request, error: RequestValidationError) -> JSONResponse:
    """Names the fields and says what each one needs, without repeating what was typed."""
    from ..core import i18n

    chosen = language(request)
    answer: dict[str, Any] = AppError("invalid").body(chosen, getattr(request.state, "id", "-"))
    for found in error.errors():
        where = [str(p) for p in found["loc"] if p not in {"body", "query"}]
        kind = {"missing": "needed", "value_error": "wrong", "string_too_long": "too_long"}.get(found["type"], "wrong")
        if found["type"] == "string_too_short":
            kind = "needed"
        reason = str(found.get("ctx", {}).get("error", ""))
        if reason == "unknown_time_zone":
            kind = "time_zone"
        if reason == "idle_longer_than_total":
            where, kind = ["idle_minutes"], "idle"
        kind = {"not_a_router": "router", "web_address": "web"}.get(reason, kind)
        if reason in WHOLE:
            where, kind = [WHOLE[reason]], {"ends_before_start": "days", "weekday": "number"}.get(reason, "needed")
        if found["type"].startswith(("greater_than", "less_than")):
            kind = "number"
        last = where[-1] if where else ""
        if last == "address" or (len(where) > 1 and where[-2] == "address"):
            where, kind = ["address"], kind if kind in {"needed", "router"} else "address"
        if last == "username" and found["type"] == "string_pattern_mismatch":
            kind = "name"
        if last == "password" and found["type"] in {"string_too_short", "string_pattern_mismatch"}:
            kind = "password"
        if where and where[-1] in {"email", "to", "from_address"} and kind == "wrong":
            kind = "email"
        answer["fields"].append({"field": ".".join(where), "message": i18n.text(chosen, "fields", kind)})
    return JSONResponse(answer, 422, media_type="application/problem+json")


@app.exception_handler(SQLAlchemyError)
def _database(request: Request, error: SQLAlchemyError) -> JSONResponse:
    log.error("request %s: %s", getattr(request.state, "id", "-"), type(error).__name__, exc_info=error)
    return _answer(request, AppError("server_error"))


@app.middleware("http")
async def _guard(request: Request, call: Callable[[Request], Awaitable[Response]]) -> Response:
    request.state.id = token_hex(8)
    length = request.headers.get("content-length", "0")
    if not length.isdigit() or int(length) > MAX_BODY:
        response: Response = _answer(request, AppError("invalid"))
    elif not await run_in_threadpool(_known_host, request):
        response = _answer(request, AppError("unknown_address"))
    else:
        try:
            response = await call(request)
        except Exception:
            log.exception("request %s failed", request.state.id)
            response = _answer(request, AppError("server_error"))
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    response.headers["X-Request-Id"] = request.state.id
    return response


def _known_host(request: Request) -> bool:
    host = request.headers.get("host", "")
    if system.host_allowed(host, None):
        return True
    try:
        with system_session() as db:
            chosen = settings.load(db, "web_certificate", settings.WebCertificate)
    except SQLAlchemyError:
        return False
    return system.host_allowed(host, chosen.name if chosen else None)


@app.get("/healthz", include_in_schema=False)
def healthz() -> Response:
    """Public: only "up" or "down"."""
    try:
        with engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return Response("down\n", 503, media_type="text/plain")
    return Response("up\n", media_type="text/plain")
