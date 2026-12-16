# Release pack (Sprint 20, pull request 3 of 3)

## Contents
- `backend/tests/test_clinic_day.py`: one clinic day through the API, from setup to payment.
- A race test in `test_appointments.py`: eight patients take one slot at once, one booking results.
- Phone and keyboard check, and the fixes it led to: pop-ups are native dialogs (focus held, Escape closes,
  focus returns); a "Skip to content" link.
- `docs/release/`: runbooks, user guides, known issues, release notes, sign-off checklist.

## How the phone check was done
Each screen for owner, reception, doctor and patient was rendered in a 375 px frame in desktop Chrome and
checked by script for sideways scrolling and unnamed fields or buttons. No new tools were installed.

## Not covered
The platform Tenants page, Safari, Firefox, a physical phone, a screen reader. User acceptance is for the
clinic's own users and is left blank in the checklist.
