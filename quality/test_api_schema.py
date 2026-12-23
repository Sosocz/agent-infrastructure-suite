"""Schema-generated requests against an operator-created loopback test tenant."""

import os
from urllib.parse import urlsplit

import requests
import schemathesis
from hypothesis import settings
from schemathesis.checks import not_a_server_error, response_schema_conformance

base = os.environ["AIS_QUALITY_API_URL"]
parsed = urlsplit(base)
if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.username or parsed.password:
    raise ValueError("This test must target a disposable loopback API")
session = requests.Session()
session.trust_env = False
document = session.get(base + "/openapi.json", timeout=5, allow_redirects=False)
document.raise_for_status()
schema = schemathesis.openapi.from_dict(document.json()).include(path_regex=r"^/v1/")


@schema.parametrize()
@settings(max_examples=6, deadline=None, derandomize=True, database=None)
def test_schema(case):
    headers = {"X-API-Key": os.environ["AIS_QUALITY_API_KEY"]}
    # These are disposable credentials; the runner never passes database credentials.
    response = case.call(
        base_url=base, session=session, headers=headers, timeout=10, allow_redirects=False
    )
    if (
        response.status_code == 503
        and response.json().get("detail")
        in {"signing_unavailable", "certificate_trust_unavailable"}
        and ("/certificate" in case.operation.path or "/check" in case.operation.path)
    ):
        # A development server can deliberately lack a configured signer.
        return
    checks = [not_a_server_error]
    if 200 <= response.status_code < 300:
        checks.append(response_schema_conformance)
    case.validate_response(response, checks=checks)
