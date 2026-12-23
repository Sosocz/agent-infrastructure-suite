"""Container startup. Migrations run first unless AIS_MIGRATE=0, for a login that cannot run them."""

import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL


def configure():
    if not os.getenv("DATABASE_URL"):
        file = os.getenv("AIS_DB_PASSWORD_FILE")
        password = Path(file).read_text().strip() if file else os.environ.pop("AIS_DB_PASSWORD")
        if not password:
            raise SystemExit("empty database password")
        os.environ["DATABASE_URL"] = URL.create(
            "postgresql+psycopg",
            username=os.getenv("AIS_DB_USER", "suite"),
            password=password,
            host=os.getenv("AIS_DB_HOST", "db"),
            database="suite",
        ).render_as_string(hide_password=False)


if __name__ == "__main__":
    configure()
    if os.getenv("AIS_MIGRATE", "1") != "0":
        command.upgrade(Config("alembic.ini"), "head")
    # Python runs on one core per process. Each process holds up to 15 database connections.
    workers = int(os.getenv("AIS_WORKERS", "1"))
    if not 1 <= workers <= 64:
        raise SystemExit("AIS_WORKERS must be between 1 and 64")
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        access_log=False,
        workers=workers,
        timeout_graceful_shutdown=20,
    )
