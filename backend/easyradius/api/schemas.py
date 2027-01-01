"""Shapes that several groups share."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import Query
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Language = Literal["en", "ar"]
Theme = Literal["system", "light", "dark"]
Role = Literal["super_admin", "admin", "helpdesk", "read_only"]
_NO_CONTROL = r"^[^\x00-\x1f\x7f]*$"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=_NO_CONTROL)]
Password = Annotated[str, Field(min_length=1, max_length=200)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Token = Annotated[str, Field(min_length=20, max_length=100)]
Email = EmailStr


Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200, pattern=_NO_CONTROL)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^[^\x00]*$")]
Kbps = Annotated[int, Field(ge=8, le=10_000_000)]
DevicesAtOnce = Annotated[int, Field(ge=1, le=1000)]
Seconds = Annotated[int, Field(ge=60, le=10 * 366 * 86400)]
Bytes = Annotated[int, Field(ge=1_000_000, le=1_000_000_000_000_000)]
Search = Annotated[str, Query(max_length=100)]


def like(q: str) -> str:
    """Finds the text anywhere. PostgreSQL can't store or find the character 0."""
    clean = q.replace("\0", "").strip()
    return "%" + clean.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def moment(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("time_zone_missing")
    if not 2000 <= value.year <= 2200:
        raise ValueError("too_far")
    return value


Moment = Annotated[datetime, AfterValidator(moment)]


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Done(BaseModel):
    ok: bool = True
