"""Pure scheduling logic: no database, no clock. Everything is local to the clinic's time zone.

Times are minutes after local midnight; dates are `datetime.date`. The service layer loads the
inputs, converts to/from UTC and applies bookings.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

Interval = tuple[int, int]  # [start, end) in minutes


@dataclass(frozen=True)
class Rule:
    day_of_week: int  # Monday = 0
    start: int
    end: int
    slot_minutes: int
    buffer_minutes: int
    types: frozenset[str]
    breaks: tuple[Interval, ...] = ()
    effective_from: date = date.min
    effective_to: date | None = None

    def applies_on(self, d: date) -> bool:
        return (
            d.weekday() == self.day_of_week
            and d >= self.effective_from
            and (self.effective_to is None or d <= self.effective_to)
        )


@dataclass(frozen=True)
class Exception_:
    """kind: leave | emergency | holiday | block (subtractive) or override (replaces the weekly rules)."""

    kind: str
    start_date: date
    end_date: date
    start: int | None = None  # None = whole day
    end: int | None = None
    windows: tuple[Interval, ...] = ()  # override only

    def covers(self, d: date) -> bool:
        return self.start_date <= d <= self.end_date

    def interval(self) -> Interval:
        return (0, 1440) if self.start is None or self.end is None else (self.start, self.end)


@dataclass(frozen=True)
class Grid:
    start: int
    end: int
    slot_minutes: int
    buffer_minutes: int
    types: frozenset[str]


@dataclass
class DayPlan:
    grids: list[Grid] = field(default_factory=list)
    forbidden: list[Interval] = field(default_factory=list)  # breaks, leave, closures, blocks
    hours: list[Interval] | None = None  # clinic operating hours; None = unrestricted


def overlaps(a: Interval, b: Interval) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _inside(inner: Interval, outer: Interval) -> bool:
    return outer[0] <= inner[0] and inner[1] <= outer[1]


def plan_for_day(
    d: date,
    rules: list[Rule],
    exceptions: list[Exception_],
    clinic_hours: dict[int, list[Interval]] | None,
    default_slot: int,
    default_types: frozenset[str],
) -> DayPlan:
    plan = DayPlan()
    todays = [e for e in exceptions if e.covers(d)]
    overrides = [e for e in todays if e.kind == "override"]
    if overrides:
        for o in overrides:
            for s, e in o.windows:
                plan.grids.append(Grid(s, e, default_slot, 0, default_types))
    else:
        for r in rules:
            if r.applies_on(d):
                plan.grids.append(Grid(r.start, r.end, r.slot_minutes, r.buffer_minutes, r.types))
                plan.forbidden.extend(r.breaks)
    for ex in todays:
        if ex.kind != "override":
            plan.forbidden.append(ex.interval())
    if clinic_hours:  # a configured week: days without an entry are closed
        plan.hours = clinic_hours.get(d.weekday(), [])
    return plan


def slots_for_day(plan: DayPlan, consultation_type: str) -> list[Interval]:
    out: list[Interval] = []
    for g in plan.grids:
        if consultation_type not in g.types:
            continue
        t = g.start
        while t + g.slot_minutes <= g.end:
            slot = (t, t + g.slot_minutes)
            t += g.slot_minutes + g.buffer_minutes
            if any(overlaps(slot, f) for f in plan.forbidden):
                continue
            if plan.hours is not None and not any(_inside(slot, h) for h in plan.hours):
                continue
            out.append(slot)
    return sorted(set(out))


def covers(plan: DayPlan, start: int, end: int) -> bool:
    """True if [start, end) lies inside working time (used to detect bookings a change would strand)."""
    if any(overlaps((start, end), f) for f in plan.forbidden):
        return False
    if plan.hours is not None and not any(_inside((start, end), h) for h in plan.hours):
        return False
    return any(_inside((start, end), (g.start, g.end)) for g in plan.grids)


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_hhmm(value: str) -> int:
    h, m = value.split(":")
    return int(h) * 60 + int(m)
