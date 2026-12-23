# Whole test suite on Linux, against PostgreSQL in another container. See docs/QUALIFICATION-PRODUCTION.md.
#   docker build -f tests/qualification/Dockerfile --build-arg PYTHON=3.13 -t ais-tests:3.13 .
FROM ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 AS uv
FROM node:24-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
RUN mkdir /work && chown node:node /work
USER node
WORKDIR /work
ARG PYTHON=3.13
ENV UV_PYTHON=$PYTHON PATH="/work/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/work:/work/sdk/python
COPY --chown=node:node pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --all-extras --all-groups --no-cache
COPY --chown=node:node package.json package-lock.json ./
COPY --chown=node:node apps/dashboard/package.json apps/dashboard/package.json
COPY --chown=node:node sdk/typescript/package.json sdk/typescript/package.json
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY --chown=node:node . .
CMD ["python", "-m", "tests.qualification.run_suite"]
