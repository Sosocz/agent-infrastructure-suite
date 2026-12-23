"""Opt-in v2 subprocess against a stable stack and a dedicated local test DB."""

import json
import os
import subprocess
from contextlib import ExitStack
from uuid import uuid4

import pytest


@pytest.mark.skipif(not os.getenv("AIS_TEST_V2_PYTHON"), reason="requires isolated v2 interpreter")
def test_profiles(db):
    from backend.core import issue, revoke
    from tests.api.test_six_profiles import PROFILES, local_server, profile_arguments

    with local_server() as base:
        for mode in ("auto", "legacy"):
            for product, name in PROFILES.items():
                with ExitStack() as stack:
                    org = uuid4().hex

                    def credential(role, org=org, stack=stack, product=product):
                        kid, key = issue(org, role, [product])
                        stack.callback(revoke, kid)
                        return kid, key

                    payload = {
                        "base": base,
                        "key": credential("manager")[1],
                        "product": product,
                        "name": name,
                        "args": profile_arguments(product, credential),
                        "mode": mode,
                    }
                    subprocess.run(
                        [os.environ["AIS_TEST_V2_PYTHON"], "-m", "integrations.mcp_v2.smoke"],
                        input=json.dumps(payload),
                        text=True,
                        check=True,
                        timeout=35,
                        env={
                            k: v
                            for k, v in os.environ.items()
                            if k.upper()
                            in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "PYTHONPATH", "WINDIR"}
                        },
                    )
