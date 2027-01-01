"""Every link between our own documents must lead somewhere, and English and Arabic guides must come in pairs."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def anchors(file: Path) -> set[str]:
    """The names GitHub gives to headings."""
    found: dict[str, int] = {}
    names = set()
    text = re.sub(r"```.*?```", "", file.read_text(encoding="utf-8"), flags=re.S)
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.M):
        plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        name = re.sub(r"[^\w\- ]", "", plain.strip().lower()).replace(" ", "-")
        names.add(name if name not in found else f"{name}-{found[name]}")
        found[name] = found.get(name, 0) + 1
    return names | set(re.findall(r'<a (?:id|name)="([^"]+)"', text))


listed = ["git", "ls-files", "-co", "--exclude-standard", "*.md"]
files = subprocess.run(listed, cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
bad = count = 0
for name in files:
    here = ROOT / name
    text = re.sub(r"`[^`\n]*`", "", re.sub(r"```.*?```", "", here.read_text(encoding="utf-8"), flags=re.S))
    for link in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"https?:|mailto:", link):
            continue
        count += 1
        path, _, anchor = link.partition("#")
        target = (here.parent / path).resolve() if path else here
        if not target.exists() or (anchor and target.suffix == ".md" and anchor not in anchors(target)):
            print(f"{name}: {link} leads nowhere")
            bad += 1
for guide in (ROOT / "docs/guides").glob("*.md"):
    other = guide.with_name(guide.name.removesuffix(".ar.md") + ".md" if ".ar." in guide.name else f"{guide.stem}.ar.md")
    if not other.exists():
        print(f"{guide.name}: {other.name} is missing")
        bad += 1
print(f"{count} links in {len(files)} documents, {bad} problems")
sys.exit(1 if bad else 0)
