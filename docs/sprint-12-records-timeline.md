# Sprint 12: medical records and patient timeline

Design: `docs/superpowers/specs/2026-12-16-records-timeline-design.md`.

## Timeline
`GET /me/patients/{id}/timeline` (patient) and `GET /appointments/{id}/timeline` (treating doctor). Newest first, with
filters `type` (repeatable), `clinic_id`, `doctor_id`, `date_from`, `date_to` and `offset` (100 per page). Dates are
judged in the source clinic's timezone. It is assembled from the source records on each request; nothing is copied.
Records of the same appointment are linked. Reports and documents are placed by their report date.

Patients see the diagnosis and chief complaint of a consultation, not the doctor's assessment or plan.

## Sharing
A grant now needs a **purpose** and can be limited to record types: visits, consultations, prescriptions, reports,
documents, allergies, conditions, medications, procedures, vaccinations, vitals. **Allergies are always included**,
because prescription warnings depend on them. Grants made earlier keep sharing everything. A type that is not shared is
left out of the chart, timeline, clinical lists, orders, report lists and file downloads, and the doctor is told which
types are missing. A clinic's own records never need consent.

## Patient documents
Patients upload with a category, description and date for themselves or a dependant, to a clinic they are registered
at. They can correct the details (`PATCH /me/documents/{id}`; earlier values are kept) or withdraw the upload, which
hides it from doctors and the timeline. The file is never changed or deleted. Staff uploads are never patient documents.

## Surgeries and vaccinations
Recorded by doctors alongside allergies, conditions and medications. Closed entries stay on the timeline as history.

## Access history
`GET /me/patients/{id}/access-history`: who opened the chart, timeline, clinical entries, reports or files, when and
from which clinic. The patient's own actions are not listed. It shows the latest 200.

## Not included
Emergency override access, automatic retention or purging, notifications (Sprint 15) and search inside files.
