"""A clock for the tests, so that they behave the same at any time of day.

Many tests move an appointment some minutes forwards or back from now and then check it in. Close to
midnight in the clinic's zone that lands on another day, and the app rightly refuses. So the tests, and
the app under test, see a time of day between 06:00 and 21:00 in India: the real one when it is already
inside that window, the nearest edge of the same day otherwise. The clock then runs on normally.

Both clocks move together: Python's `datetime` and `date`, and the test database's `now()`. `app.core`
(sign-in tokens, rate limits) compares only Python times with each other and keeps the real one.

To run the suite as though it were some other moment: TEST_CLOCK=22:30 (India time, the nearest one).
"""

import math
import os
import sys
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def safe(now: datetime) -> datetime:
    local = now.astimezone(IST)
    if local.hour < 6:
        return local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local.hour >= 21:
        return local.replace(hour=21, minute=0, second=0, microsecond=0)
    return local


def _nearest(now: datetime, hhmm: str) -> datetime:
    hour, minute = (int(x) for x in hhmm.split(":"))
    same_day = now.astimezone(IST).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return min((same_day + timedelta(days=d) for d in (-1, 0, 1)), key=lambda t: abs(t - now))


def _offset() -> timedelta:
    now = datetime.now(UTC)
    pretend = os.environ.get("TEST_CLOCK")
    shift = (_nearest(now, pretend) if pretend else safe(now)) - now
    # whole seconds, so the database can be moved by exactly the same amount; rounded up to stay in the window
    return timedelta(seconds=math.ceil(shift.total_seconds()))


OFFSET = _offset()  # one value for the whole run, so Python and the database agree

# A `now()` in its own schema. The search path below puts it ahead of the built-in one, both in queries
# and in the column defaults the migrations create.
DATABASE_SQL = """
create schema if not exists testclock;
create or replace function testclock.now() returns timestamptz language sql stable as
  $$ select pg_catalog.now() + coalesce(nullif(current_setting('testclock.offset', true), ''), '0s')::interval $$;
"""


def database_options() -> str:
    """For PGOPTIONS, so that every connection the run opens reads the same clock."""
    return f"-c search_path=public,testclock,pg_catalog -c testclock.offset={int(OFFSET.total_seconds())}s"


class _Like(type):
    """Lets `isinstance(value, datetime)` still accept ordinary values where the name is replaced."""

    def __instancecheck__(cls, value):
        return isinstance(value, cls.__base__)


def install() -> None:
    """Replaces the `datetime` and `date` names in the app's and the tests' modules."""
    offset = OFFSET

    class Clock(datetime, metaclass=_Like):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + offset

    class Calendar(date, metaclass=_Like):
        @classmethod
        def today(cls):
            return (datetime.now() + offset).date()

    for name, module in list(sys.modules.items()):
        if name == __name__ or name.startswith("app.core"):
            continue
        if not (name in ("conftest", "mcp_server") or name.startswith(("app.", "tests.", "mcp_server."))):
            continue
        for attr, real, fake in (("datetime", datetime, Clock), ("date", date, Calendar)):
            if getattr(module, attr, None) is real:
                setattr(module, attr, fake)
