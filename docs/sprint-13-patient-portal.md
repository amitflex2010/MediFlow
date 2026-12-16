# Sprint 13: patient portal and health dashboard

Design: `docs/superpowers/specs/2026-12-16-patient-portal-design.md`.

## Home
`GET /me/patients/{id}/dashboard`, one family member at a time: up to 5 upcoming and 5 recent appointments, things to
do (unverified contacts, incomplete profile, unconfirmed bookings, ordered tests), the 3 latest prescriptions and
reports, and follow-ups. A follow-up comes from an issued prescription's follow-up date and disappears once a later
appointment with that doctor exists (or 90 days after the date).

## Finding a doctor and appointments
Search by name, city, specialization and clinic (`GET /discover/filters` lists the last two), open a doctor's profile
with fees and clinics, and book. My appointments shows upcoming or past, for everyone or one family member.

## Health trends
`GET /me/patients/{id}/health-trends?date_from&date_to`: blood pressure, weight and BMI from recorded vitals; fasting
glucose, HbA1c, total cholesterol, HDL, LDL and triglycerides from report results.

- A lab value is picked up by its **result name** (the list is in `records/trends.py`); a test a clinic names
  differently is not charted. It is still on the report.
- Each unit is a separate chart. Values are never converted.
- Only numbers are plotted. Voided results, withdrawn reports and reports marked entered-in-error are left out.
- An empty chart says "No readings". Nothing is labelled normal or abnormal; the range printed on the report is shown
  in the readings table as printed.

## Children who turn 18
For a profile with relationship `child` aged 18 or over, the account owner can still book and manage appointments, and
can see and revoke existing sharing. Records, documents, prescriptions, reports, trends and access history are closed
(`403 adult_dependant`), nothing new can be shared, and the date of birth is locked. Until then there is no lock, so an
owner could change the date of birth beforehand. The young adult gets records from the clinic; moving them to their own
login is not built. Spouse, parent, sibling and other profiles are unchanged.

The self-entered health details on the profile itself (blood group, allergies and so on) stay visible to the owner.

## Phones
The menu collapses under 720 px and tables stack into labelled rows under 640 px.

## Not included
Patient-recorded readings, notifications (Sprint 15) and billing (Sprint 14).
