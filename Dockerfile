FROM ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 AS uv
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS debian
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/srv/.venv/bin:$PATH"
WORKDIR /srv
COPY pyproject.toml uv.lock ./
ARG AIS_PROFILE=base
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv,readonly \
 case "$AIS_PROFILE" in base) set -- ;; topology) set -- --extra topology ;; *) exit 2 ;; esac \
 && uv sync --frozen --no-dev --no-install-project --no-cache "$@" && useradd --system --no-create-home suite \
 && mkdir -m 0700 /srv/keys && chown suite:suite /srv/keys \
 && /usr/local/bin/python -m pip uninstall -y pip \
 && /usr/local/bin/python -c "import shutil, ensurepip; from pathlib import Path; shutil.rmtree(Path(ensurepip.__file__).parent / '_bundled')"
# Keep only the application dependencies installed in this runtime profile.
RUN --mount=type=bind,source=third-party-licenses,target=/inventory,readonly python - <<'PY'
import importlib.metadata as md
import json
import re
from pathlib import Path
from packaging.utils import canonicalize_name

src = Path("/inventory")
out = Path("/usr/share/doc/ais")
out.mkdir(parents=True)
bom = json.loads((src / "sbom.cdx.json").read_text())
components = {c["bom-ref"]: c for c in bom["components"]}
sections = re.split(r"(?m)(?=^===== (?:pypi|npm):)", (src / "NOTICES.txt").read_text())[1:]
texts = {s.split(" | ", 1)[0][6:]: s for s in sections}
installed = {}
for dist in md.distributions():
    ref = "pypi:" + canonicalize_name(dist.name) + "@" + dist.version
    if ref not in components or ref not in texts or "No local notice text" in texts[ref]:
        raise SystemExit("Missing runtime notice for " + ref)
    installed[ref] = components[ref]
bom["components"] = [installed[r] for r in sorted(installed)]
(out / "sbom.cdx.json").write_text(json.dumps(bom, indent=2) + "\n")
(out / "NOTICES.txt").write_text("Installed Python dependencies. See image evidence for native and OS components.\n\n" + "".join(texts[r] for r in sorted(installed)))
PY
# /srv/keys: certificate issuer private keys (AIS_SIGNING_KEY_DIR), mount a private volume here.
COPY backend/ backend/
COPY integrations/verify/cooperative.py integrations/verify/recovery.py integrations/verify/
COPY infrastructure/migrations/ infrastructure/migrations/
COPY alembic.ini ./
USER suite
RUN python -c "from backend import qualification; from integrations.verify import cooperative, recovery"
EXPOSE 8000
CMD ["python", "-m", "backend.serve"]

# Keep the locked glibc wheels, while using a maintained minimal runtime with
# its package database intact for vulnerability and license scanners.
FROM cgr.dev/chainguard/wolfi-base:latest@sha256:a3d83c66a74e1b56efd55040a69a92e1f7b6d23176636e404379be291b7902f2 AS wolfi-driver
RUN apk add --no-cache python-3.13 python-3.13-dev postgresql-18-dev build-base
ADD --checksum=sha256:6591572660e5e7d34bfc8eacad1886414feed3d11ba6e5fb9a6278e1ffc4ee3c https://files.pythonhosted.org/packages/fe/00/4f16c92d5f4779a39a8dbae36f07f152f5429f74a931e42ea5791d7ec6fc/psycopg_c-3.3.10.tar.gz /tmp/psycopg_c-3.3.10.tar.gz
RUN printf 'setuptools==84.1.0\nwheel==0.48.0\n' > /tmp/constraints.txt
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv,readonly \
 uv pip install --python /usr/bin/python3.13 --target /out --no-deps \
 --build-constraint /tmp/constraints.txt /tmp/psycopg_c-3.3.10.tar.gz

# Remove the obsolete native copies before copying layers into the final image.
# No wheel RECORD is rewritten: the deliberate replacement is inventoried separately.
FROM debian AS wolfi-wheelset
USER root
RUN python - <<'PY'
from pathlib import Path
import shutil

deps = Path('/srv/.venv/lib/python3.13/site-packages')
for path in ('psycopg_binary', 'psycopg_binary.libs', 'psycopg_binary-3.3.10.dist-info'):
    shutil.rmtree(deps / path)
zlib = deps / 'ortools/.libs/libz.so.1'
if zlib.exists():
    zlib.unlink()
    zlib.symlink_to('/usr/lib/libz.so.1')
PY

FROM cgr.dev/chainguard/wolfi-base:latest@sha256:a3d83c66a74e1b56efd55040a69a92e1f7b6d23176636e404379be291b7902f2 AS wolfi
RUN apk upgrade --no-cache && apk add --no-cache python-3.13 libstdc++ libpq-18 zlib \
 glibc-2.44=2.44-r38 glibc-2.44-locale-posix=2.44-r38 \
 ld-linux-2.44=2.44-r38 libcrypt1-2.44=2.44-r38
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv/deps:/srv PSYCOPG_IMPL=c
WORKDIR /srv
COPY --from=wolfi-wheelset /srv/.venv/lib/python3.13/site-packages /srv/deps
COPY --from=wolfi-driver /out/ /srv/deps/
COPY --from=debian /srv/backend /srv/backend
COPY --from=debian /srv/integrations /srv/integrations
COPY --from=debian /srv/infrastructure /srv/infrastructure
COPY --from=debian /srv/alembic.ini /srv/alembic.ini
RUN mkdir -m 0700 /srv/keys && chown 65532:65532 /srv/keys
COPY --from=debian /usr/share/doc/ais /usr/share/doc/ais
RUN python - <<'PY'
import ctypes
import json
import re
from pathlib import Path
import psycopg

assert psycopg.__version__ == '3.3.10' and psycopg.pq.__impl__ == 'c'
assert psycopg.pq.version() == psycopg.pq.__build_version__
deps = Path('/srv/deps')
assert not list(deps.glob('psycopg_binary*'))
zlib = deps / 'ortools/.libs/libz.so.1'
if zlib.is_symlink():
    assert zlib.readlink() == Path('/usr/lib/libz.so.1')
    library = ctypes.CDLL(str(zlib))
    library.zlibVersion.restype = ctypes.c_char_p
    assert tuple(map(int, library.zlibVersion().decode().split('.'))) >= (1, 4)
out = Path('/usr/share/doc/ais')
bom = json.loads((out / 'sbom.cdx.json').read_text())
bom['components'] = [c for c in bom['components'] if c['name'] != 'psycopg-binary']
bom['components'].append({'type': 'library', 'name': 'psycopg-c', 'version': '3.3.10',
    'bom-ref': 'pypi:psycopg-c@3.3.10', 'purl': 'pkg:pypi/psycopg-c@3.3.10',
    'licenses': [{'license': {'id': 'LGPL-3.0-only'}}]})
(out / 'sbom.cdx.json').write_text(json.dumps(bom, indent=2) + '\n')
parts = re.split(r'(?m)(?=^===== (?:pypi|npm):)', (out / 'NOTICES.txt').read_text())
parts = [s for s in parts if not s.startswith('===== pypi:psycopg-binary@')]
license_text = (deps / 'psycopg_c-3.3.10.dist-info/licenses/LICENSE.txt').read_text()
parts.append('===== pypi:psycopg-c@3.3.10 | LGPL-3.0-only =====\n' + license_text + '\n')
(out / 'NOTICES.txt').write_text(''.join(parts))
PY
USER 65532:65532
RUN ["python", "-c", "import sys; assert sys.version_info[:2] == (3, 13); from backend import qualification; from integrations.verify import cooperative, recovery"]
EXPOSE 8000
CMD ["python", "-m", "backend.serve"]
