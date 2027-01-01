"""Every part that we ship must have a license that fits GPL-2.0-or-later. Run it after packaging/bundle/build.sh."""

import json
import re
import sys
from email.parser import HeaderParser
from pathlib import Path

ROOT = Path(__file__).parent.parent
GOOD = {
    "0BSD", "Apache-2.0", "BSD", "BSD-2-Clause", "BSD-3-Clause", "CC0-1.0", "GPL-2.0-or-later", "ISC", "LGPL-3.0-only",
    "LGPL-3.0-or-later", "MIT", "MIT-CMU", "MIT-0", "MPL-2.0", "OFL-1.1", "PSF-2.0", "Python-2.0", "Unlicense", "Zlib",
    "BlueOak-1.0.0", "CC-BY-4.0",
}  # fmt: skip
OLD_NAMES = {  # packages that don't use the short names yet
    "GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0-only",
    "MIT License": "MIT", "Apache Software License": "Apache-2.0", "BSD License": "BSD", "Apache 2.0": "Apache-2.0",
    "Apache License 2.0": "Apache-2.0",
    "ISC License (ISCL)": "ISC", "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0", "The Unlicense (Unlicense)": "Unlicense",
    "Python Software Foundation License": "PSF-2.0",
}  # fmt: skip


def fits(text: str) -> bool:
    """`A OR B` needs one good name, `A AND B` needs all."""
    return any(all(part in GOOD for part in re.split(r"\s+AND\s+", way.strip("() "))) for way in re.split(r"\s+OR\s+", text))


def python_parts() -> dict[str, str]:
    found = {}
    for file in (ROOT / "out/bundle/python/lib").glob("python3.*/site-packages/*.dist-info/METADATA"):
        about = HeaderParser().parsestr(file.read_text(encoding="utf-8"))
        classes = [c.rsplit(" :: ", 1)[1] for c in about.get_all("Classifier", []) if c.startswith("License :: OSI")]
        text = about["License-Expression"] or " AND ".join(OLD_NAMES.get(c, c) for c in classes) or about["License"] or "?"
        found[f"{about['Name']} {about['Version']}"] = OLD_NAMES.get(text, text)
    return found


def web_parts() -> dict[str, str]:
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))
    return {
        f"{path.rsplit('node_modules/', 1)[1]} {about['version']}": about.get("license", "?")
        for path, about in lock["packages"].items()
        if path and not about.get("dev") and not about.get("link")
    }


everything = python_parts() | web_parts()
bad = {name: text for name, text in everything.items() if not fits(text)}
for name, text in sorted(bad.items()):
    print(f"{name}: {text}")
print(f"{len(everything)} parts checked, {len(bad)} with a license that doesn't fit")
sys.exit(1 if bad or len(everything) < 30 else 0)  # noqa: PLR2004
