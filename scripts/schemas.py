"""Run with python -m scripts.schemas from the repository root."""

import json
from pathlib import Path

from backend.attestations import (
    Claims,
    ClaimsV2,
    ClaimsV3,
    ClaimsV4,
    ClaimsV5,
    Registry,
    SignedCertificate,
)
from backend.main import app
from backend.schemas import Event
from scripts.api_docs import render

if __name__ == "__main__":
    root = Path("schemas")
    root.mkdir(exist_ok=True)
    for name, value in [
        ("event-v1", Event.model_json_schema()),
        ("openapi", app.openapi()),
        ("certificate-v1", Claims.model_json_schema()),
        ("certificate-v2", ClaimsV2.model_json_schema()),
        ("certificate-v3", ClaimsV3.model_json_schema()),
        ("certificate-v4", ClaimsV4.model_json_schema()),
        ("certificate-v5", ClaimsV5.model_json_schema()),
        ("dsse-v1", SignedCertificate.model_json_schema()),
        ("trust-v1", Registry.model_json_schema()),
    ]:
        (root / f"{name}.json").write_text(
            json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
        )
    Path("docs/api-reference.md").write_text(render(), encoding="utf-8", newline="\n")
