# Analytics Implementation Plan

**Spec:** `docs/superpowers/specs/2026-12-16-analytics-design.md`. Native execution.

## Review Focus
- Money figures equal the billing day summary; cancelled invoices are not counted as billed.
- Clinic-local dates at day boundaries; empty ranges give zeros and no division errors.
- Doctor trends and the review list never show unshared data from another clinic.
- Limits never compare different units.
- CSV cells cannot run as spreadsheet formulas.

## Tasks
- [ ] 1. `modules/analytics/`, migration 0015, permission, API.
- [ ] 2. `tests/test_analytics.py`.
- [ ] 3. Analytics, My workload and visit trends pages; completeness line on charts.
- [ ] 4. Docs, README, verification, browser check.
