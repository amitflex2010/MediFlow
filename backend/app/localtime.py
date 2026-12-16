"""Today's date where the clinics are. The server runs on UTC, a day behind until 05:30 in India."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Kolkata")  # where a date belongs to no particular clinic


def today() -> date:
    return datetime.now(ZONE).date()
