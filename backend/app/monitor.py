"""Watches the running system and emails the operator: `python -m app.monitor`.

It runs on the same server, so it cannot report that the server itself is down: use an outside uptime
check on /api/v1/ready for that.
"""

import logging
import shutil
import time
import urllib.request
import uuid

from app.core import state
from app.core.config import get_settings
from app.core.logging import configure_logging

log = logging.getLogger("app.monitor")
EVERY = 300
REPEAT = 24 * 3600  # a problem still there is mentioned again after a day
API_URL = "http://backend:8000/api/v1/ready"


def api_up() -> bool:
    try:
        with urllib.request.urlopen(API_URL, timeout=10) as r:
            return r.status == 200
    except OSError:
        return False


def problems(now: float, since: float) -> dict[str, str]:
    found: dict[str, str] = {}
    if not api_up():
        found["api"] = "The application is not answering, or it cannot reach the database."
    worker = state.age("worker", now)
    if worker is None or worker > EVERY:
        found["worker"] = "The background worker has stopped: no reminders or notices are being sent."
    backup = state.age("backup", now)
    if backup is None or backup > 26 * 3600:
        found["backup"] = "No backup has succeeded in the last 26 hours."
    if n := state.errors_since(since):
        found["errors"] = f"{n} unexpected error(s) in the application since the last check. See the logs."
    disk = shutil.disk_usage(get_settings().storage_dir)
    if disk.used / disk.total > 0.9:
        found["disk"] = "The disk is more than 90% full."
    return found


def changes(found: dict[str, str], told: dict[str, float], now: float) -> list[str]:
    """What is worth an email: new problems, day-old ones, and recoveries. Updates `told`."""
    lines = []
    for key, text in found.items():
        if key not in told or now - told[key] >= REPEAT:
            lines.append(text)
            told[key] = now
    for key in [k for k in told if k not in found]:
        del told[key]
        lines.append(f"Resolved: {key}.")
    return lines


def send(lines: list[str]) -> None:
    from app.modules.notifications.delivery import SmtpTransport  # it imports the models

    body = "\n".join(lines)
    log.warning("alert: %s", body)
    to = get_settings().alert_email
    if to:
        SmtpTransport().send(to, "MediFlow", "MediFlow needs attention", body, str(uuid.uuid4()))


def main() -> None:
    from app.db import models  # noqa: F401

    configure_logging(get_settings().log_level)
    told: dict[str, float] = {}
    since = time.time()
    time.sleep(EVERY)  # let everything start
    while True:
        now = time.time()
        try:
            before = dict(told)
            if lines := changes(problems(now, since), told, now):
                try:
                    send(lines)
                except Exception:
                    told.clear()
                    told.update(before)  # try again next time
                    raise
            since = now
        except Exception:
            log.exception("monitor pass failed")
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
