# Sprint 7: receptionist operations

## Check-in and the queue
Checking a patient in (`confirmed -> checked_in`) puts them in their doctor's queue for the day:
- A **queue number** is issued per clinic, doctor and clinic-local day, restarting at 1 each day. It is allocated under a
  database lock and a unique index, so simultaneous check-ins can never share a number.
- The **arrival** is recorded relative to the slot: `early` (15+ minutes before), `late` (15+ minutes after), else `on_time`.
  Early and late patients are not turned away; they are labelled so staff can decide.
- **Order of calling:** priority patients first, then check-in order (not slot order, so a late arrival does not jump a
  patient who has been waiting).
- States seen in the queue: `waiting` (checked in), `called` (the doctor or desk called them), `in_consultation`.
  Completed patients leave the list and are counted.
- **Duplicate check-in** is refused (`409`, nobody changes place). Concurrent requests on one appointment are serialised
  with a row lock.
- **Reverse a check-in:** back to `confirmed` with a mandatory reason; the number is released (never reused) and the
  patient re-enters at the back if checked in again. Not possible once the consultation has started, and not for walk-ins
  (cancel them instead).
- **Walk-ins** are booked on the current slot and join the queue at once.

## Calling and consultation
- `POST /queue/call-next`: a doctor calls from their own queue; staff name the doctor. It is idempotent: if someone has
  been called and has not started, that patient is returned, so nobody is skipped by a double click.
- Call, withdraw a call, prioritise and remove priority are on `POST /appointments/{id}/queue`.
- A doctor cannot start a second consultation while one is in progress (`409 doctor_busy`).
- Receptionist and doctor read the **same** queue endpoint; scope differs only by role (staff: their clinics, doctor: own).

## Priority cases
Only a clinic admin or the doctor (`queue:priority`) can mark or clear priority; a **reason is mandatory**, and the change
is written to the appointment history and the audit log with who and why. Receptionists cannot (assumption below).

## Dashboard
`GET /front-desk/dashboard` (front desk and clinic admins): today's counts by status, walk-ins, average wait,
the next 10 expected arrivals and a doctor-wise day with each doctor's appointments and queue length. "Today" is the
clinic's own calendar day. The screen refreshes itself every 30 seconds; the queue screen every 15.

## Patient operations
Quick search, walk-in registration and contact editing exist from Sprint 3. New here:
- The staff patient view lists `missing_fields` (mobile, address, emergency contact).
- **Verify contact:** the desk sends a code to the patient's own phone or email and types in what the patient reads out.
  Requests are throttled and audited; wrong codes count against the attempt limit.
- Clinic-specific history: `GET /appointments?patient_id=...` is scoped to the caller's clinics.

## Notes
Operational notes on an appointment (`appointment_notes`, append-only) for the desk; readable by the doctor, never by
patients. They are for logistics, not clinical content.

## What the front desk cannot see
Receptionists and clinic admins have no `clinical:read`: health profile fields stay hidden, and prescriptions and clinical
notes (later sprints) will require that permission.

## Assumptions to confirm
- Receptionists may call and withdraw calls but cannot set priority (clinic admin or doctor only). Say if the desk should.
- Queue order is priority then arrival, not appointment time.
- Arrival tolerance is 15 minutes either side of the slot (a constant; can become a clinic setting).
- Check-in is allowed any time on the appointment day; early arrivals simply queue.
- Patient notifications about check-in and queue progress wait for Sprint 9.
