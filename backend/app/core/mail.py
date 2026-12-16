"""Account emails: invitations and password resets. Patient messages go through the notification queue."""

import logging
import uuid

from app.core.config import get_settings

log = logging.getLogger(__name__)


def _send(to: str, subject: str, intro: str, path: str, token: str) -> None:
    s = get_settings()
    if not s.smtp_host:
        log.warning("account email not sent: email is not configured")
        return
    from app.modules.notifications.delivery import SmtpTransport  # it imports the models

    body = (
        f"{intro}\n\n{s.app_url.rstrip('/')}{path}?token={token}\n\n"
        f"The link works once and expires in {s.one_time_token_hours} hours."
    )
    try:
        SmtpTransport().send(to, "MediFlow", subject, body, str(uuid.uuid4()))
    except Exception as e:  # the account exists either way; "Forgot password" sends a new link
        log.warning("account email failed: %s", type(e).__name__)


def invite(to: str, token: str) -> None:
    intro = "An account has been set up for you on MediFlow. Choose your password to start:"
    _send(to, "Activate your MediFlow account", intro, "/activate", token)


def reset(to: str, token: str) -> None:
    intro = "A password reset was asked for. If that was not you, ignore this email."
    _send(to, "Reset your MediFlow password", intro, "/reset-password", token)
