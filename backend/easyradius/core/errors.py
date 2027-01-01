"""Errors that people see: what went wrong and how to fix it, in their language."""

from typing import Any

from . import i18n

STATUS = {
    "not_signed_in": 401,
    "wrong_sign_in": 401,
    "wrong_code": 401,
    "second_step_expired": 401,
    "wrong_password": 403,
    "not_allowed": 403,
    "csrf": 403,
    "password_again": 403,
    "two_factor_first": 403,
    "wrong_setup_code": 403,
    "role_too_high": 403,
    "not_found": 404,
    "already_set_up": 409,
    "email_in_use": 409,
    "last_super_admin": 409,
    "not_yourself": 409,
    "busy": 409,
    "too_many_attempts": 429,
    "email_not_sent": 502,
    "server_error": 500,
    "helper_unavailable": 503,
}


class AppError(Exception):
    def __init__(self, code: str, *, field: str | None = None, technical: str | None = None, **values: Any):
        super().__init__(code)
        self.code = code
        self.field = field
        self.technical = technical
        self.values = values

    @property
    def status(self) -> int:
        return STATUS.get(self.code, 422)

    def body(self, language: str, request_id: str) -> dict[str, Any]:
        def part(name: str) -> str:
            return i18n.text(language, "errors", f"{self.code}.{name}", **self.values)

        found: dict[str, Any] = {
            "type": f"about:easyradius/{self.code}",
            "code": self.code,
            "title": part("title"),
            "how_to_fix": part("fix"),
            "fields": [],
            "request_id": request_id,
        }
        if self.field:
            found["fields"] = [{"field": self.field, "message": f"{part('title')} {part('fix')}"}]
        if self.technical:
            found["detail"] = self.technical
        return found
