"""Sends generated input to every address of the API: nothing may crash, and nothing is open by accident."""

import os

import pytest
import schemathesis
from hypothesis import HealthCheck, given, settings
from starlette.testclient import TestClient

from easyradius.api.app import app
from easyradius.radius.fr3 import client

schema = schemathesis.openapi.from_dict(app.openapi())
OPERATIONS = [found.ok() for found in schema.get_all_operations()]
EXAMPLES = int(os.environ.get("ER_EXAMPLES", "25"))
OPEN = {  # everything else needs a signed-in admin
    "GET /api/v1/setup", "POST /api/v1/setup/claim", "GET /api/v1/auth/session", "POST /api/v1/auth/login",
    "POST /api/v1/auth/second-factor", "POST /api/v1/auth/forgot-password", "POST /api/v1/auth/reset-password",
    "POST /api/v1/auth/check-link", "POST /api/v1/auth/logout",
}  # fmt: skip


def _send(client: TestClient, case: schemathesis.Case):
    sent = case.as_transport_kwargs(base_url="https://203.0.113.7")
    sent["headers"] = {k: v for k, v in (sent.get("headers") or {}).items() if k.isascii() and str(v).isascii()}
    sent.pop("cookies", None)
    return client.request(
        **{k: v for k, v in sent.items() if k in {"method", "url", "json", "data", "params", "headers"}}
    )


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda o: o.label)
def test_generated_input(operation, boss, monkeypatch) -> None:
    # No login service runs here. Waiting the full 5 seconds for it each time would show nothing more.
    monkeypatch.setitem(client.sign_in.__kwdefaults__, "timeout", 0.05)
    signed_in = dict(boss.http.cookies)

    @given(case=operation.as_strategy())
    @settings(max_examples=EXAMPLES, deadline=None, database=None, suppress_health_check=list(HealthCheck))
    def run(case: schemathesis.Case) -> None:
        boss.http.cookies.update(signed_in)
        answer = _send(boss.http, case)
        # There is no helper and no login service here; saying so is right. Anything else above 500 is a crash.
        assert answer.status_code < 500 or answer.json()["code"] in {"helper_unavailable", "no_answer"}, answer.text
        assert answer.headers["x-content-type-options"] == "nosniff"
        if answer.status_code >= 400:
            assert answer.json()["how_to_fix"]  # every refusal says how to fix it

    run()


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda o: o.label)
def test_nothing_is_open_by_accident(operation, browser) -> None:
    path = operation.full_path.replace("{", "").replace("}", "")
    answer = browser.http.request(operation.method.upper(), path, json={})
    if operation.label not in OPEN:
        assert answer.status_code == 401, (operation.label, answer.text)
