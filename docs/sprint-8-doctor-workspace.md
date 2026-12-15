# Sprint 8: doctor workspace and patient context

## Doctor dashboard (`GET /doctor/dashboard`)
Doctors only, and only their own appointments (other doctors at the same clinic are invisible). Filters: clinic, date, status.
Returns today's totals, the whole day, who is **in consultation**, who is **waiting** (priority first, then queue number)
and the next 10 **upcoming** appointments. "Today" is the clinic's own day. The screen is **My day** (`/workspace`) and
refreshes every 15 seconds.

## Appointment actions
Start consultation, complete, and record no-show use the Sprint 6 lifecycle, so the dashboard, queue and chart can never
disagree about status. New in this sprint:
- A **doctor can record a no-show**, but only after the slot start time and with a reason (`422 reason_required`).
  Receptionists keep their existing no-show control.
- The `actions` list on each row is computed server-side; the screen only shows what the API offers.

## Patient chart (`GET /appointments/{id}/chart`, screen `/workspace/:id`)
Contains demographics and clinic registration, alerts (allergies, conditions, minor), the appointment with queue
position and arrival, what the patient reported about themselves, and the sections previous visits, consultations,
prescriptions, medications, lab reports and vitals. Sections for modules not built yet say "Not recorded yet" rather than
being hidden; Sprints 9 to 11 add providers to `records/service.py::PROVIDERS` and the chart picks them up with the same
source, author and consent rules, with no change to the access logic.

Each entry carries its **source** (clinic and organisation, or "reported by the patient"), **author**, date and whether
it is shown **via consent**. Self-reported data is labelled as not verified by a clinician.

### Who can open a chart
Only the treating doctor, through an appointment of their own that is confirmed, active or completed, at a clinic where
they are still active. Anyone else gets 404 (another doctor's appointment) or 403 (receptionist, admin, patient, other
tenant). Cancelled, no-show and unapproved requests do not open a chart (`409 chart_unavailable`). Every opening is
written to the audit log with the clinic and whether consent was used. `GET /patients/{id}/chart?clinic_id=` opens it
without an appointment but needs an existing treatment relationship at that clinic.

## Cross-clinic records and consent
- A clinic's records are visible to its own doctors without consent.
- Records held by **any other clinic**, including another clinic of the same organisation, appear only while the patient
  has an **active consent** naming the clinic being worked from. Without it, the chart says so.
- The patient (or guardian who owns the profile) grants, lists and revokes consent (`/me/patients/{id}/consents`),
  optionally with an end date; the screen is **Record sharing**. Granting again replaces the previous grant. Grant and
  revoke are audited. Expired or revoked consent stops access immediately, because it is checked on every chart opening.
- Consent history is kept (revoked rows are not deleted).

## Assumptions to confirm
- Consent is per patient profile and per receiving **clinic** (not per doctor, not per record type).
- A doctor who is not the treating doctor cannot open the chart even at the same clinic; a covering-doctor or referral
  flow is not modelled yet.
- Clinic admins cannot open charts (no clinical permission), consistent with Sprint 7.
- The only record type that exists to share today is completed visits; richer records follow in Sprints 9 to 12.
