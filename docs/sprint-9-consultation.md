# Sprint 9: consultation and clinical documentation

## Workflow
`POST /appointments/{id}/consultation` opens the consultation (idempotent) once the appointment is **in consultation**.
It is pre-filled with the booking reason and symptoms. Statuses: `draft` (opened) -> `in_progress` (first save) ->
`finalized`. Screen: `/workspace/:id/consult`.

- **Save and resume:** `PUT` saves any subset of fields; fields not sent are untouched, `null` clears one. Each save
  needs the `version` the doctor was editing; if someone saved in between the save is refused (`409 stale_version`) so
  two tabs or devices cannot overwrite each other silently.
- **Fields:** chief complaint, symptoms, duration, relevant history, examination, assessment, plan, notes.
- **Diagnoses:** several per consultation, searchable from a starter ICD-10 list or free text; exactly one primary
  (enforced in the API and by a unique index). Code and label are copied onto the consultation, so later catalogue edits
  change nothing already written. The list is a search aid, never a recommendation.
- **Finalize** needs a chief complaint and a primary diagnosis (`422 incomplete_consultation` lists what is missing). By
  default it also completes the appointment in the same transaction; `complete_appointment: false` leaves it open.
- **Appointment guard:** an appointment cannot be completed while its consultation is not finalized
  (`409 consultation_not_finalized`). Appointments with no consultation can still be completed as before.

## Finalized records cannot be silently changed
- API: saves and re-finalizing are refused (`409 consultation_finalized`).
- Database: a trigger rejects any UPDATE/DELETE of a finalized consultation and any change to its diagnoses, so a bug or
  a direct query cannot rewrite it either. Consultations can never be deleted.
- **Addenda** (`POST .../consultation/addenda`) are the only amendment route: dated, attributed to the author, with a
  reason, append-only. The original text stays as written.
- **Revisions:** every save, the finalization and each addendum store a full snapshot (who, when), append-only.

## Vitals
`POST /appointments/{id}/vitals`: blood pressure, pulse, temperature, height, weight, respiratory rate, SpO2, with
measurement time and source (clinician, device, patient). Allowed from check-in onwards. Values are range-checked,
converted to canonical units (°C, cm, kg) and the units **as entered** are kept. BMI is calculated from height and
weight in the same record only; nothing is guessed from older records. Vitals are append-only (trigger).

## Allergies, conditions, medications
Recorded by the doctor as `clinical_items` tagged with the clinic, author and time. They are never deleted: an entry is
closed as `resolved` or `entered_in_error` with a reason, and the audit log keeps it. Duplicates of an active entry are
refused. A consultation records when current medications were reviewed. Entries from other clinics are visible read-only,
and only with the patient's consent (Sprint 8 rules); they cannot be closed from another clinic.

## Chart
Finalized consultations, vitals, allergies, conditions and medications now appear in the chart with source clinic, author
and date, and clinician-recorded allergies and conditions also show as alerts. Drafts do not appear. Prescriptions and lab
reports still read "Not recorded yet" (Sprints 10 and 11).

## Access
Only the treating doctor (clinical write/read plus their own appointment) can read or document. Other doctors get 404,
receptionists, admins, patients and other tenants get 403. New permission `clinical:write` is held by doctors only.
Starting, finalizing, addenda, clinical items, vitals and every read are audited.

## Assumptions to confirm
- Only the treating doctor documents; nurses or assistants recording vitals need a role that does not exist yet.
- The diagnosis list is a small starter set (about 35 common ICD-10 entries) so search works on day one. A full licensed
  catalogue can replace it without changing anything else; free text covers the gaps meanwhile.
- A finalized consultation is corrected with addenda only, not by "re-opening" it.
- Patients cannot see their consultations yet (patient portal, Sprint 13).
