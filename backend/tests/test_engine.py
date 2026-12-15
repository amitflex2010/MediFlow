from datetime import date

from app.modules.scheduling.engine import (
    Exception_,
    Rule,
    covers,
    plan_for_day,
    slots_for_day,
)

MON = date(2027, 3, 1)  # a Monday
IN = frozenset({"in_person"})


def rule(start=540, end=720, slot=30, buffer=0, breaks=(), **kw):
    return Rule(0, start, end, slot, buffer, kw.pop("types", IN), tuple(breaks), **kw)


def slots(rules, excs=(), hours=None, d=MON, ctype="in_person"):
    return slots_for_day(plan_for_day(d, rules, list(excs), hours, 15, IN), ctype)


def test_basic_grid_and_buffer():
    assert slots([rule()]) == [(540, 570), (570, 600), (600, 630), (630, 660), (660, 690), (690, 720)]
    assert slots([rule(slot=30, buffer=10)])[:3] == [(540, 570), (580, 610), (620, 650)]
    assert slots([rule(start=540, end=560, slot=30)]) == []  # window shorter than a slot


def test_break_removes_overlapping_slots_but_keeps_grid_alignment():
    s = slots([rule(breaks=[(605, 625)])])  # 10:05-10:25 overlaps 10:00 and 10:30? (600-630 only)
    assert (600, 630) not in s and (570, 600) in s and (630, 660) in s


def test_wrong_weekday_effective_dates_and_types():
    assert slots([rule()], d=date(2027, 3, 2)) == []
    assert slots([rule(effective_from=date(2027, 3, 8))]) == []
    assert slots([rule(effective_to=date(2027, 2, 28))]) == []
    assert slots([rule(effective_from=MON, effective_to=MON)]) != []
    assert slots([rule()], ctype="teleconsultation") == []


def test_leave_holiday_block_and_emergency_subtract():
    full = Exception_("leave", MON, MON)
    assert slots([rule()], [full]) == []
    assert slots([rule()], [Exception_("holiday", MON, MON)]) == []
    half = Exception_("leave", MON, MON, 540, 600)
    assert slots([rule()], [half])[0] == (600, 630)
    block = Exception_("block", MON, MON, 630, 660)
    assert (630, 660) not in slots([rule()], [block])
    emergency = Exception_("emergency", MON, MON, 0, 1440)
    assert slots([rule()], [emergency]) == []
    assert slots([rule()], [Exception_("leave", date(2027, 3, 2), date(2027, 3, 3))]) != []


def test_override_replaces_weekly_rules():
    ov = Exception_("override", MON, MON, windows=((840, 900),))
    assert slots([rule()], [ov]) == [(840, 855), (855, 870), (870, 885), (885, 900)]  # default 15-min slots
    # leave still wins over an override
    assert slots([rule()], [ov, Exception_("leave", MON, MON)]) == []


def test_clinic_hours_clip_and_close_days():
    hours = {0: [(600, 660)]}
    assert slots([rule()], hours=hours) == [(600, 630), (630, 660)]
    assert slots([rule()], hours={1: [(540, 720)]}) == []  # Monday not listed = closed
    assert len(slots([rule()], hours=None)) == 6


def test_covers_for_change_impact():
    plan = plan_for_day(MON, [rule(breaks=[(600, 630)])], [], None, 15, IN)
    assert covers(plan, 540, 570)
    assert not covers(plan, 600, 630)  # inside a break
    assert not covers(plan, 700, 730)  # runs past the window
    assert not covers(plan, 480, 510)  # before the window
