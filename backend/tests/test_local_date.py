"""The server runs on UTC, which is still "yesterday" from midnight to 05:30 in India."""

import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from app.modules.patients import schemas, service

NIGHT = datetime(2027, 1, 1, 20, 0, tzinfo=UTC)  # 01:30 on 2 January in India
INDIA_TODAY = date(2027, 1, 2)


@pytest.fixture
def server_at_night(monkeypatch):
    """Every app module sees the clock of a UTC server at NIGHT."""

    class Instant(datetime):
        @classmethod
        def now(cls, tz=None):
            return NIGHT.astimezone(tz) if tz else NIGHT.replace(tzinfo=None)

    class Day(date):
        @classmethod
        def today(cls):
            return NIGHT.date()

    for name, module in list(sys.modules.items()):
        if not name.startswith("app."):
            continue
        for attr, real, fake in (("datetime", datetime, Instant), ("date", date, Day)):
            value = getattr(module, attr, None)
            if isinstance(value, type) and issubclass(value, real):
                monkeypatch.setattr(module, attr, fake)


def test_a_baby_born_today_in_india_can_be_registered(server_at_night):
    born = schemas.PatientFields._dob(INDIA_TODAY)
    assert born == INDIA_TODAY


def test_age_turns_over_at_midnight_in_india(server_at_night):
    assert service.age_on(date(2000, 1, 2)) == 27


def test_no_code_takes_the_date_from_utc():
    app = Path(__file__).parent.parent / "app"
    wrong = re.compile(r"date\.today\(\)|now\(UTC\)\.date\(\)|\bnow\.date\(\)")
    found = [
        f"{path.relative_to(app)}:{number}"
        for path in app.rglob("*.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if wrong.search(line) and ".between(" not in line  # a wide search, narrowed per clinic
    ]
    assert found == []
