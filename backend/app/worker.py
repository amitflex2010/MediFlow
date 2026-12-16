"""Background delivery: `python -m app.worker`."""

import logging
import time

from app.core import state
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db import models  # noqa: F401  (registers every table)
from app.db.session import SessionLocal
from app.modules.notifications.delivery import SmtpTransport, tick

log = logging.getLogger("app.worker")
INTERVAL_SECONDS = 10


def main() -> None:
    configure_logging(get_settings().log_level)
    transport = SmtpTransport()
    log.info("notification worker started")
    while True:
        try:
            with SessionLocal() as db:
                sent = tick(db, transport)
            state.beat("worker")  # only after a pass that worked
            if sent:
                log.info("sent %d notifications", sent)
        except Exception:
            log.exception("worker pass failed")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
