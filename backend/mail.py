"""One-time code delivery. No provider or network use by default."""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from uuid import uuid4

from fastapi import BackgroundTasks

logger = logging.getLogger(__name__)


def message(address, token, purpose):
    mail = EmailMessage()
    mail["To"] = address
    mail["From"] = os.environ.get("AIS_MAIL_FROM", "no-reply@example.invalid")
    invitation = purpose == "invitation"
    mail["Subject"] = (
        "Your Agent Infrastructure Suite invitation"
        if invitation
        else "Verify your Agent Infrastructure Suite email"
    )
    action = "accept your organization invitation" if invitation else "verify your email"
    hours = 72 if invitation else 48
    mail.set_content(
        f"Use this one-time code to {action} in the AIS portal. It expires in {hours} hours.\n\n{token}\n\nIf you did not expect this message, ignore it."
    )
    return mail


def send(config, address, token, purpose):
    try:
        msg = message(address, token, purpose)
        if config == "file":
            directory = Path(os.environ["AIS_MAIL_DIR"])
            if (
                os.getenv("AIS_DEV_MODE") != "1"
                or not directory.is_absolute()
                or not directory.is_dir()
            ):
                raise ValueError("private_directory_required")
            if os.name != "nt" and directory.stat().st_mode & 0o077:
                raise ValueError("private_directory_required")
            with (directory / (uuid4().hex + ".eml")).open("xb") as target:
                if os.name != "nt":
                    os.fchmod(target.fileno(), 0o600)
                target.write(msg.as_bytes())
            return
        if config != "smtp":
            raise ValueError("invalid_backend")
        sender = os.environ["AIS_MAIL_FROM"]
        host = os.environ["AIS_SMTP_HOST"]
        port = int(os.environ.get("AIS_SMTP_PORT", "465"))
        user = os.environ["AIS_SMTP_USER"]
        password = (
            Path(os.environ["AIS_SMTP_PASSWORD_FILE"]).read_text(encoding="utf-8").rstrip("\r\n")
        )
        if not (sender and host and user and password):
            raise ValueError("missing_mail_config")
        with smtplib.SMTP_SSL(
            host, port, timeout=10, context=ssl.create_default_context()
        ) as server:
            server.login(user, password)
            server.send_message(msg, from_addr=sender, to_addrs=[address])
    except (OSError, ValueError, KeyError, UnicodeError, IndexError):
        # SMTP errors may contain sensitive text. Never log the exception or message.
        logger.error("One-time code delivery failed")


def delivery(tasks: BackgroundTasks, address, token, purpose):
    mode = os.getenv("AIS_MAIL_BACKEND", "disabled")
    if mode == "disabled":
        if os.getenv("AIS_DEV_MODE") == "1":
            return {"delivery": "returned_dev_mode", "token": token}
        return {"delivery": "operator_required"}
    if mode == "file" and os.getenv("AIS_DEV_MODE") != "1":
        return {"delivery": "operator_required"}
    if mode not in {"file", "smtp"}:
        return {"delivery": "operator_required"}
    # FastAPI runs this only after session_auth(scope="function") commits.
    tasks.add_task(send, mode, address, token, purpose)
    return {"delivery": "queued"}
