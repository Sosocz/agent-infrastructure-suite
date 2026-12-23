import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

out = {}
for d in ["dist/t72-candidate", "dist/t72-c1-integration", "research/finalization/local"]:
    for p in Path(d).glob("*.zip"):
        with ZipFile(p) as z:
            current = {}
            files = [line.split("  ", 1) for line in z.read("SHA256SUMS").decode().splitlines()]
            assert len(set(z.namelist())) == len(z.namelist()) == len(files) + 1
            assert {n for h, n in files} == set(z.namelist()) - {"SHA256SUMS"}
            for h, n in files:
                assert sha256(z.read(n)).hexdigest() == h
                if n in [
                    "integrations/transfer/resume.py",
                    "integrations/agent_team/team.py",
                    "backend/modules/sync.py",
                    "backend/modules/runtime.py",
                    "integrations/verify/cooperative.py",
                    "integrations/remote.py",
                    "backend/core.py",
                    "backend/billing.py",
                    "backend/main.py",
                ]:
                    current[n] = sha256(Path(n).read_bytes()).hexdigest() == h
            out[p.as_posix()] = {
                "sha256": sha256(p.read_bytes()).hexdigest(),
                "files": len(files),
                "matching_sources": current,
            }
            print(p, len(files), current)
print(json.dumps(out, indent=2))
