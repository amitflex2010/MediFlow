# Release checklist and sign-off

## Automated evidence (`pytest` in `backend/`)
| Scenario from the sprint plan | Where it is tested |
|---|---|
| A whole clinic day, setup to payment | `test_clinic_day.py` |
| Tenant isolation, roles, cross-clinic access | `test_isolation.py`, `test_access_matrix.py` (every operation × every role) |
| Consent-based sharing | `test_records.py`, `test_consultations.py` |
| Double booking, including 8 at the same moment | `test_appointments.py` |
| Leave, closures, availability | `test_scheduling.py` |
| Sign-in, sessions, lockout, request limits | `test_auth.py`, `test_security.py` |
| File upload and download permissions | `test_labs.py`, `test_doctors.py` |
| Audit of clinical and money actions | per module; `test_clinic_day.py` |
| Background sending and retries | `test_notifications.py`, `test_staff_notices.py` |
| Alerts | `test_monitor.py` |

Interoperability flows are out of scope (deferred).

## Checked by hand on 2026-12-16
- [x] Screens for clinic owner, reception, doctor and patient at 375 px width in Chrome: no sideways
      scrolling, every field and button named
- [x] Keyboard: skip link; dialog opens, holds focus, closes with Escape and returns focus
- [x] Backup, full data loss and restore on a local production copy
- [x] Load: 20 simultaneous readers, no failures (laptop)

## Before go-live
- [ ] Items 1–5 in [known-issues.md](known-issues.md)
- [ ] Production install, restore drill and load test on the real server
- [ ] First clinic set up and one full day rehearsed with test patients

## User acceptance
Each person follows their part of [user-guides.md](user-guides.md) on test data and notes what blocked them.

| Role | Tasks to try | Name | Date | Accept? | Notes |
|---|---|---|---|---|---|
| Clinic owner/admin | Set up clinic, doctor, hours, prices | | | | |
| Doctor | A consultation with prescription and lab order | | | | |
| Reception | Register, book, walk-in, queue, bill | | | | |
| Patient | Sign up, book, see prescription and bill, on their own phone | | | | |

**Release decision:** __________  **By:** __________  **Date:** __________
