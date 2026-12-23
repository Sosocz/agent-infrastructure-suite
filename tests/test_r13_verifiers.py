"""R13 regression: Python and TypeScript offline verifiers must agree on adversarial certificates.

The bench lives in research/validation/r13_adversarial.py (independent DSSE PAE, ephemeral keys).
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    shutil.which("node") is None, reason="node required for the TypeScript verifier"
)
def test_python_and_typescript_verifiers_agree_on_adversarial_cases():
    run = subprocess.run(
        [sys.executable, str(ROOT / "research/validation/r13_adversarial.py")],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=120,
    )
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
    assert "ECART" not in run.stdout
    assert "signer contradiction: refused" in run.stdout
