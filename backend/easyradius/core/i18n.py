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


def count(language: str, key: str, number: int) -> str:
    """“1 day”, “3 days”. Arabic has a form for one, for two, for 3 to 10, and for more."""
    group, name = key.split(".")
    form = {1: "one", 2: "two"}.get(number, "few" if 3 <= number % 100 <= 10 else "many")
    return text(language, group, f"{name}.{form}", n=number)
