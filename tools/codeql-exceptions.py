"""Takes the known, unavoidable weak-hash results out of CodeQL's report before it goes to GitHub.

CodeQL's own configuration can switch off a rule for the whole project, or skip a file for all rules. We want neither:
only this one rule is left out, and only in the two files that speak RADIUS. It stays active everywhere else, and
every other rule still checks these two files. Decision: docs/decisions/0026-codeql-weak-hash-exceptions.md

Usage: python3 tools/codeql-exceptions.py <folder with the .sarif files>
"""

import json
import sys
from collections import Counter
from pathlib import Path

RULE = "py/weak-sensitive-data-hashing"
# These standards demand MD5 and SHA-1. With any other hash, a router or FreeRADIUS would not understand us.
# The hashes sign, hide or answer messages on the way to the login service. No password is stored with them.
FILES = {
    # RFC 2865: hides the password in a request and signs the answer, with MD5. RFC 2866: signs a usage report, with MD5.
    # RFC 3579: Message-Authenticator, which is HMAC-MD5.
    "backend/agent/probe.py",
    # RFC 1994: CHAP, with MD5. RFC 2759: the challenge of MS-CHAPv2, with SHA-1.
    "backend/easyradius/radius/fr3/client.py",
}


def rule_of(result: dict) -> str | None:
    return result.get("ruleId") or result.get("rule", {}).get("id")


def excepted(result: dict) -> bool:
    """Every place of the result must be in one of the files. A result without a place is kept."""
    places = [p["physicalLocation"]["artifactLocation"]["uri"] for p in result.get("locations", [])]
    return rule_of(result) == RULE and bool(places) and FILES.issuperset(places)


def test_of(result: dict) -> str:
    places = [p["physicalLocation"]["artifactLocation"]["uri"] for p in result.get("locations", [])]
    return next((f" in {p}" for p in places if p.startswith("backend/tests/")), "")


def clean(report: dict) -> list[dict]:
    """Changes the report and returns what was taken out."""
    out = []
    for run in report["runs"]:
        out += [r for r in run.get("results", []) if excepted(r)]
        run["results"] = [r for r in run.get("results", []) if not excepted(r)]
    return out


if __name__ == "__main__":
    reports = sorted(Path(sys.argv[1]).rglob("*.sarif"))
    if not reports:
        sys.exit("No report of CodeQL found")
    for path in reports:
        report = json.loads(path.read_text())
        out = clean(report)
        path.write_text(json.dumps(report))
        print(f"{path.name}: {sum(len(r['results']) for r in report['runs'])} results kept, {len(out)} taken out")
        # The log is public, so results that count are shown without their place. GitHub's "Security" tab has the details.
        # Only for a test the file is named: tests are not part of the program.
        for (rule, place), number in Counter(
            (rule_of(r), test_of(r)) for run in report["runs"] for r in run["results"]
        ).items():
            print(f"  kept: {number} x {rule}{place}")
        for result in out:
            place = result["locations"][0]["physicalLocation"]
            print(f"  taken out: {RULE} {place['artifactLocation']['uri']}:{place['region']['startLine']}")
