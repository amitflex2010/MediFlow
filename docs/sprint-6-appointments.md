# Sprint 6: appointment lifecycle

## Model
- `appointments`: one visit. It owns a `slot_reservations` row (Sprint 5), so double booking is prevented by the same
  database constraint. Fields: reference (`MF-XXXX-XXXX`, random so it cannot be guessed or counted), status, source,
  reason/symptoms, reschedule count, cancellation details.
- `appointment_status_history`: append-only (database trigger), one row per creation, status change and reschedule,
  with actor, reason and detail.
- A second exclusion constraint stops a **patient** holding two overlapping live appointments, with any doctor or clinic.

## Lifecycle
`requested -> confirmed -> checked_in -> waiting -> in_consultation -> completed`, with `cancelled` available until the
consultation starts and `no_show` from `confirmed`. Completed, cancelled and no-show are final.

| Who | May do |
|---|---|
| Patient (own and family profiles) | book, cancel, reschedule (inside the policy windows) |
| Receptionist / clinic admin | book (front desk, phone, walk-in), confirm or reject requests, check in, mark waiting, no-show, cancel, reschedule |
| Doctor | start and complete their own consultations only |

Rules enforced on the server: valid transitions only; check-in only on the day of the visit (clinic time zone); no-show
only after the start time; cancelling or rejecting needs a reason. Each appointment response lists the `actions` the
caller may take next, so screens do not duplicate the rules.

- **Requests:** if the doctor's clinic setting `requires_approval` is on, a patient booking starts as `requested` and holds
  the slot until the clinic confirms or rejects it. Staff bookings and walk-ins skip approval. A patient rescheduling a
  confirmed approval-required appointment returns it to `requested`.
- **Walk-in:** booked on the slot happening now and created already `checked_in`.
- **Reschedule:** keeps the reference and history; the new slot is reserved atomically. If it is taken, nothing changes.

## Booking policy
Defaults come from settings and each clinic can override under `settings.booking`
(`window_days`, `min_notice_minutes`, `cancel_cutoff_minutes`):

| Rule | Default | Applies to |
|---|---|---|
| Book at most this far ahead | 60 days | everyone |
| Book at least this long before the slot | 120 minutes | patients |
| Cancel or reschedule at least this long before | 240 minutes | patients (staff may override) |
| Unconfirmed hold | 5 minutes | slot holds |

A patient may always withdraw a `requested` appointment. `GET /clinics/{id}/booking-policy` shows the rules to screens.

## Discovery
`GET /discover/doctors` (patients only) lists **verified** doctors with an active association at an active clinic of an
active organisation, with fee, types, approval need and specialisations. Filters: name, specialization, clinic, city.
`/discover/doctors/{id}/availability` returns only slots the patient could actually book (policy applied).
A patient booking registers them at that clinic automatically (their choice of clinic is the consent).

## Visibility
Patients see only appointments of profiles they own; doctors only their own; staff those at clinics they work at. Anything
else, including another organisation's appointment, answers 404.

## Assumptions to confirm
- Only verified doctors can be booked by patients (staff can book any active doctor).
- Staff are not bound by the minimum-notice or cancellation cutoff.
- Patient may not hold two overlapping appointments even across clinics.
- Notifications (confirmation, reminders) arrive in Sprint 9; the reference number is shown on screen for now.
- Rebooking after a cancellation is a new appointment (the cancelled one keeps its history).
