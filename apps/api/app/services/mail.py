"""Transactional email via stdlib SMTP.

Enabled when SMTP_HOST and SMTP_FROM are configured. When not configured,
sending returns False (callers surface this honestly); in non-production the
link is logged so local development can click through.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _send(to: str, subject: str, body: str, *, dev_log_label: str) -> bool:
    settings = get_settings()
    if not settings.email_enabled:
        if settings.app_env.strip().lower() != "production":
            logger.warning("SMTP not configured; %s for %s: %s", dev_log_label, to, body)
        return False
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_from
    message["To"] = to
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_tls:
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return True
    except Exception:
        logger.exception("Failed to send %s to %s", dev_log_label, to)
        return False


def send_verification_email(to: str, link: str) -> bool:
    return _send(
        to,
        "Verify your RecallOS email",
        (
            "Welcome to RecallOS.\n\n"
            "Confirm this email address to finish setting up your account:\n"
            f"{link}\n\n"
            "The link expires in 24 hours. If you didn't create a RecallOS "
            "account, ignore this email.\n"
        ),
        dev_log_label="verification link",
    )


def send_password_reset_email(to: str, link: str) -> bool:
    return _send(
        to,
        "Reset your RecallOS password",
        (
            "We received a request to reset your RecallOS password.\n\n"
            "Choose a new password here:\n"
            f"{link}\n\n"
            "The link expires in 30 minutes and works once. If you didn't ask "
            "for a reset, you can ignore this email — your password is unchanged.\n"
        ),
        dev_log_label="password reset link",
    )
