"""Texts of the server in all languages. One file per language, the same keys in each."""

import json
from functools import cache
from importlib.resources import files

LANGUAGES = ("en", "ar")
DEFAULT = "en"


@cache
def _texts(language: str) -> dict[str, dict[str, str]]:
    raw = files("easyradius").joinpath(f"locales/{language}.json").read_text(encoding="utf-8")
    loaded: dict[str, dict[str, str]] = json.loads(raw)
    return loaded


def choose(*wanted: str | None) -> str:
    """The first known language; understands an Accept-Language header too."""
    for value in wanted:
        for part in (value or "").split(","):
            code = part.split(";")[0].strip().lower().split("-")[0]
            if code in LANGUAGES:
                return code
    return DEFAULT


def text(language: str, group: str, key: str, **values: object) -> str:
    found = _texts(language).get(group, {}).get(key)
    if found is None:
        raise KeyError(f"missing text {group}.{key} in {language}")
    return found.format(**values) if values else found
