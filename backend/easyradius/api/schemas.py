"""Shapes that several groups share."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Language = Literal["en", "ar"]
Theme = Literal["system", "light", "dark"]
Role = Literal["super_admin", "admin", "helpdesk", "read_only"]
_NO_CONTROL = r"^[^\x00-\x1f\x7f]*$"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=_NO_CONTROL)]
Password = Annotated[str, Field(min_length=1, max_length=200)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Token = Annotated[str, Field(min_length=20, max_length=100)]
Email = EmailStr


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Done(BaseModel):
    ok: bool = True
