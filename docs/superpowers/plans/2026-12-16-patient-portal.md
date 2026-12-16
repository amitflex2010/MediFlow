# Patient portal: implementation plan

**Spec:** `docs/superpowers/specs/2026-12-16-patient-portal-design.md`. Native execution; no commits until asked.

## Review focus
- An adult child's records must be closed on every patient route, including direct ids and files.
- Trends must never join different units, or show voided, withdrawn or entered-in-error values.
- Dashboard must not leak another account's data; follow-ups disappear once booked.
- No text on the dashboard or charts interprets a value.

## Tasks (tests in `backend/tests/test_portal.py`)
- [ ] 1. `patients.service.records_open / ensure_records / get_records`; apply to every patient record route.
- [ ] 2. `GET /me/patients/{id}/health-trends?date_from&date_to` (`records/trends.py`).
- [ ] 3. `GET /me/patients/{id}/dashboard` (`records/dashboard.py`).
- [ ] 4. Frontend: dashboard home, doctor filters and profile, upcoming/past, trends page, mobile layout.
- [ ] 5. Docs, README, full verification.
