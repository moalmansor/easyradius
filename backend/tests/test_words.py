"""One glossary for everything people read. Technical words stay out of the main screens."""

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
GLOSSARY = yaml.safe_load((ROOT / "glossary/glossary.yaml").read_text())
# Words that are forbidden for one idea but normal English (or a product name) for another.
NORMAL = {"volume", "switch", "suspend", "gateway", "profile", "extend", "revert", "probe", "kick", "bind", "—"}
# Texts that appear only inside an Advanced section.
ADVANCED = {"email.starttls", "email.tls", "field.smtpPort", "field.smtpSecurity", "settings.smtp_port"}

PRODUCTS = re.compile(r"(Google|Microsoft) Authenticator")


def texts() -> Iterator[tuple[str, str, str]]:
    files = [*(ROOT / "frontend/src/locales").rglob("*.json"), *(ROOT / "backend/easyradius/locales").glob("*.json")]
    assert len(files) >= 6
    for file in files:

        def walk(node: object, path: str) -> Iterator[tuple[str, str]]:
            if isinstance(node, dict):
                for key, value in node.items():
                    yield from walk(value, f"{path}.{key}" if path else key)
            else:
                yield path, str(node)

        for key, text in walk(json.loads(file.read_text()), ""):
            yield str(file.relative_to(ROOT)), key, PRODUCTS.sub("", text)


def forbidden() -> set[str]:
    found = {w for group in ("things", "actions") for entry in GLOSSARY[group] for w in entry["never"]}
    return {w for w in found if w.lower() not in NORMAL and w.casefold() not in {"vlan id"}}


def test_no_technical_words_on_main_screens():
    words = sorted(forbidden(), key=len, reverse=True)
    exact = [w for w in words if w.isupper()]  # NAS, VLAN, LDAP
    loose = [w for w in words if not w.isupper()]
    pattern = re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, exact))})(?![\w-])")
    other = re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, loose))})(?![\w-])", re.IGNORECASE)
    bad = [
        (file, key, hit[0])
        for file, key, text in texts()
        if key not in ADVANCED and (hit := pattern.search(text) or other.search(text))
    ]
    assert bad == []


def test_units_and_names():
    for file, key, text in texts():
        assert not re.search(r"\b(bytes|KiB|MiB|GiB|octets?)\b", text), (file, key)
        assert not re.search(r"\b(wifi|WIFI|Wifi)\b(?![@.\w-])", text), (file, key)
        assert "EasyRadius" not in text and "Easy Radius" not in text, (file, key)


@pytest.mark.parametrize("group", ["things", "actions", "states", "advanced"])
def test_glossary_is_complete_and_documented(group):
    document = (ROOT / "docs/design/glossary.md").read_text()
    for entry in GLOSSARY[group]:
        name = entry.get("word") or entry["en"]
        assert name in document, name
        assert re.search(r"[\u0600-\u06ff]", entry["ar"]), name
