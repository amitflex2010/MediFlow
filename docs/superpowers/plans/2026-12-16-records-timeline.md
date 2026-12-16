# Records and patient timeline: implementation plan

**Goal:** one patient timeline, patient documents, selective sharing and access history.
**Spec:** `docs/superpowers/specs/2026-12-16-records-timeline-design.md`
**Execution:** native (in session). No commits until the user asks.

## Global constraints
- Out-of-scope ids return 404. Files and results are never changed or deleted.
- A clinic's own records never need consent. Existing grants (no type list) mean all types.
- Allergies are in every share.

## Review focus
- A type not shared must be absent from chart, timeline, item/vitals lists, orders, reports and file fetch.
- Withdrawn documents must be gone for doctors, including direct file URLs.
- Staff must not be able to create an upload the patient can then edit.
- Access history must never list another patient's events or the patient's own actions.
- Date filters must use the clinic's local date.

## Tasks (each: failing test in `backend/tests/test_records.py`, then code, then pass)
- [ ] 1. Migration 0012: `record_consents.purpose, record_types`; `reports.category, description,
  withdrawn_at, withdrawn_by`; `report_metadata_changes` (append-only); clinical item kinds
  `procedure`, `vaccination`; `report_protected` allows metadata edits on patient uploads only.
- [ ] 2. Sharing: `records.service.shared_types(db, patient_id, clinic_id) -> frozenset[str]`; `ConsentIn`
  gets `purpose` (required) and `record_types`; apply in chart, consultations, prescriptions, labs.
- [ ] 3. Documents: category and description on patient upload; `PATCH /me/documents/{id}`,
  `POST /me/documents/{id}/withdraw`, `GET /me/documents/{id}/history`; staff cannot use source `patient`.
- [ ] 4. Timeline: `records/timeline.py`; `GET /appointments/{id}/timeline`,
  `GET /me/patients/{id}/timeline` with `type, clinic_id, doctor_id, date_from, date_to, offset`.
- [ ] 5. Access history: `GET /me/patients/{id}/access-history`; audit item, vitals and order reads.
- [ ] 6. Frontend: timeline page (both roles), sharing purpose and types, access history, document edit.
- [ ] 7. Docs, README, full verification (pytest, ruff, mypy, alembic check, lint, build, tests, Docker).
