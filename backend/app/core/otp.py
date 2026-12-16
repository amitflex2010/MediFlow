"""One-time-code delivery. Email goes over SMTP when configured; there is no SMS provider yet."""

import logging
import uuid
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import AppError

log = logging.getLogger(__name__)


class OtpSender(Protocol):
    def send(self, channel: str, destination: str, code: str) -> None: ...


class DefaultOtpSender:
    """Emails the code when SMTP is configured. There is no SMS provider: outside development, say so
    rather than claim a code was sent. Development exposes the code on screen instead."""

    def send(self, channel: str, destination: str, code: str) -> None:
        s = get_settings()
        if channel != "email" or not s.smtp_host:
            log.info("otp issued via %s (delivery provider not configured)", channel)
            if s.environment != "development":
                raise AppError(
                    422, "channel_unavailable", "Text messages are not set up. Verify by email instead."
                )
            return
        from app.modules.notifications.delivery import SmtpTransport  # it imports the models

        try:
            SmtpTransport().send(
                destination,
                "MediFlow",
                "Your verification code",
                f"Your MediFlow verification code is {code}. Do not share it.",
                str(uuid.uuid4()),
            )
        except Exception as e:
            log.warning("otp email failed: %s", type(e).__name__)
            raise AppError(502, "delivery_failed", "The code could not be sent. Try again shortly") from e


_sender: OtpSender = DefaultOtpSender()


def get_sender() -> OtpSender:
    return _sender


def set_sender(sender: OtpSender) -> None:
    global _sender
    _sender = sender
