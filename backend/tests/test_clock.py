"""The tests' own clock: day-of rules must not depend on when the suite happens to run."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text

from app.modules.appointments import service
from tests import clock


def ist(day, hour, minute=0):
    return datetime(2027, 3, day, hour, minute, tzinfo=clock.IST)


@pytest.mark.parametrize(
    ("real", "seen"),
    [
        (ist(10, 12, 0), ist(10, 12, 0)),  # daytime: the real time
        (ist(10, 23, 58), ist(10, 21, 0)),  # minutes added would reach tomorrow
        (ist(10, 0, 10), ist(10, 6, 0)),  # minutes taken away would reach yesterday
        (ist(10, 3, 0), ist(10, 6, 0)),  # the date in UTC is still yesterday
    ],
)
def test_the_clock_keeps_clear_of_midnight(real, seen):
    assert clock.safe(real.astimezone(UTC)) == seen


def test_the_app_and_the_tests_read_the_same_clock():
    here, there = datetime.now(clock.IST), service._now().astimezone(clock.IST)
    assert abs((there - here).total_seconds()) < 5
    assert 6 <= here.hour <= 21
    assert date.today() == datetime.now().date()


def test_the_database_reads_the_same_clock(db):
    there = db.execute(text("select now()")).scalar()
    assert abs((there - datetime.now(UTC)).total_seconds()) < 5
    # column defaults (created_at and the like) were created against the tests' now(), not the built-in one
    bound = db.execute(
        text(
            "select count(*) from pg_depend d join pg_proc p on p.oid = d.refobjid "
            "join pg_namespace n on n.oid = p.pronamespace "
            "where d.classid = 'pg_attrdef'::regclass and n.nspname = 'testclock' and p.proname = 'now'"
        )
    ).scalar()
    assert bound > 0


def test_python_and_the_database_are_moved_by_exactly_the_same_amount():
    # any fraction kept by one and not the other leaves "expires now" rows still in the app's future
    seconds = clock.OFFSET.total_seconds()
    assert seconds == int(seconds)
    assert clock.database_options().endswith(f"testclock.offset={int(seconds)}s")
