# Sprint 12: medical records and patient timeline (design)

Approved in conversation on 2026-12-16. Scope is Sprint 12 of `MediFlow_End_to_End_Sprint_Plan.md`.

## Intent
One record per patient, on a single timeline, that the patient and the treating doctor can trust, with
sharing the patient controls.

## Goals
- Date-ordered timeline for the patient (own and dependants') and the treating doctor, filtered by record
  type, clinic, doctor and date range; each event has detail, source, author and links to its appointment.
- Patient documents: upload with category, description and date per profile; correct the details; withdraw.
- Doctors record surgeries/procedures and vaccinations alongside conditions.
- Sharing has a required purpose and a chosen set of record types; it can expire and be revoked.
- Patients see who opened their records, when and from which clinic.

## Not goals
Emergency override access; automatic retention or purging; notifications (Sprint 15); search inside files.

## Approaches considered
1. Timeline assembled from the existing chart providers (chosen): no copy of clinical data, so nothing can
   drift from the source record. Cost: assembled per request, so capped per source.
2. A stored event table written by every module: faster to page, but needs backfill and can disagree
   with the source.

Sharing: by record type (chosen) gives patients control, at the risk that a doctor misses something; the
chart therefore states which types are not shared. The alternative, all or nothing plus a purpose, was not taken.

## Decisions
- Record types for sharing: visits, consultations, prescriptions, reports, documents, allergies, conditions,
  medications, procedures, vaccinations, vitals. Existing grants have no type list and keep meaning "all".
- A type not shared is withheld everywhere another clinic's data could appear: chart, timeline, clinical
  item and vitals lists, lab orders, report lists and files.
- A clinic's own records never need consent.
- **Change made while planning:** allergies are part of every share and cannot be left out, because
  prescription allergy warnings depend on them. The sharing screen says so.
- Patient documents reuse the report file store (same validation, hashing, authorised download and
  immutability). A document is a report row with source `patient` plus a category and description.
  Metadata may be corrected; each change keeps the previous values. The file is never changed.
- Withdrawing a document hides it from doctors and the timeline; the file and history are kept.
- Patient-authored entries are labelled as such wherever they appear.
- Access history lists views and downloads by clinic staff, not the patient's own actions, and shows the
  staff member's name, clinic, action and time. It never shows other patients or internal identifiers.

## Left to the builder
Endpoint shapes, screen layout, page size limits.
