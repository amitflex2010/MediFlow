# Sprint 5: scheduling and availability

## Model
- `doctor_schedules`: weekly working hours of a doctor at a clinic (day, start, end, slot length, buffer,
  consultation types, breaks, valid-from/to). Times are minutes after **local** midnight of the clinic.
- `schedule_exceptions`: `leave` and `emergency` (doctor, all or one clinic), `block` (a time range on one day),
  `override` (replaces the weekly hours on given dates), `holiday` (clinic closure).
- `slot_reservations`: a hold (`held`, expires after `SLOT_HOLD_MINUTES`, default 5) or a confirmed `booked` slot.
  Sprint 6 turns booked reservations into appointments.
- Pure logic lives in `scheduling/engine.py` (no database, no clock) so it is unit-tested directly.

## Slot generation
Slots are generated on the fly from rules, never stored. For a date: override windows if any, otherwise the weekly
rules valid that day; minus breaks, leave, emergencies, blocks and clinic closures; clipped to the clinic's
operating hours (if the clinic has configured hours, a day without hours is closed). Past slots and slots already
held or booked are removed. Slot length defaults to the doctor-at-clinic setting. Stored in UTC, displayed in the
clinic's time zone.

## Double booking
Two PostgreSQL exclusion constraints are the final authority:
- `ex_doctor_schedule_overlap`: a doctor cannot have overlapping working hours, **even at different clinics**.
- `ex_reservation_overlap`: a doctor cannot have two overlapping held/booked slots, even at different clinics.
Concurrent requests for one slot: exactly one wins, the other gets `409 slot_taken`. Expired holds are released lazily
whenever availability is read or a slot is held.

## Changing a schedule that has bookings
Narrowing hours, deactivating a schedule, adding leave, or closing the clinic is refused with `409 schedule_conflict`
listing the affected bookings. Repeating the request with `force=true` applies it and flags those bookings
`needs_attention` for a person to reschedule. Emergency leave never blocks: it applies and flags. Bookings are never
silently moved or cancelled (rescheduling comes in Sprint 6 and notifications in Sprint 9).

## Access
- Admins (`schedule:manage`) manage any doctor's schedule and clinic closures; a doctor manages their own schedule and leave.
- Receptionists and admins read availability and hold/confirm/release slots (`booking:reserve`) at their clinics.
- Doctors and clinics of another tenant answer 404. Every change is audited.

## Assumptions to confirm
- Booking window, minimum notice and cancellation rules are not enforced yet (Sprint 6, needs your policy decisions).
- Time zone is per clinic. Daylight-saving transitions are handled by the zone database but not specially tested.
- One schedule row is one continuous block; a split shift is two rows.
- A hold needs a patient registered at the clinic to be confirmed.
