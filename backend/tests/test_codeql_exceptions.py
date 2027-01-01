import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location("codeql_exceptions", ROOT / "tools/codeql-exceptions.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

WEAK = "py/weak-sensitive-data-hashing"
PROBE, CLIENT = "backend/agent/probe.py", "backend/easyradius/radius/fr3/client.py"


def result(rule, *files):
    place = [{"physicalLocation": {"artifactLocation": {"uri": f}, "region": {"startLine": 1}}} for f in files]
    return {"ruleId": rule, "locations": place}


def test_only_the_weak_hash_rule_in_the_two_radius_files_is_left_out():
    unavoidable = [result(WEAK, PROBE), result(WEAK, CLIENT)]
    real = [
        result(WEAK, "backend/easyradius/core/crypto.py"),  # the same rule in any other file
        result(WEAK, "other/" + PROBE),
        result(WEAK, PROBE, "backend/easyradius/core/crypto.py"),
        result(WEAK),
        result("py/clear-text-logging-sensitive-data", PROBE),  # any other rule in the same files
        result("py/weak-cryptographic-algorithm", CLIENT),
    ]
    report = {"runs": [{"results": [*unavoidable, *real]}, {"results": []}]}
    assert tool.clean(report) == unavoidable
    assert report["runs"][0]["results"] == real


def test_the_exceptions_are_exactly_two_files_that_exist():
    assert {PROBE, CLIENT} == tool.FILES
    assert all((ROOT / f).is_file() for f in tool.FILES)
