"""One-time-code delivery. Real SMS/email providers plug in here (Sprint 15)."""

import logging
from typing import Protocol

log = logging.getLogger(__name__)


class OtpSender(Protocol):
    def send(self, channel: str, destination: str, code: str) -> None: ...


class LogOtpSender:
    """Development sender: nothing is delivered; the code is exposed by the API in development."""

    def send(self, channel: str, destination: str, code: str) -> None:
        log.info("otp issued for %s via %s (delivery provider not configured)", destination, channel)


_sender: OtpSender = LogOtpSender()


def get_sender() -> OtpSender:
    return _sender


def set_sender(sender: OtpSender) -> None:
    global _sender
    _sender = sender
