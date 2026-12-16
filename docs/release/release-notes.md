# MediFlow 1.0 release candidate

2026-12-16

## What it does
- Organisations with several clinics; roles for owner, admin, doctor, receptionist and patient
- Patient self-registration and family profiles; front-desk registration without duplicates
- Doctor profiles and verification, schedules, leave and holidays
- Online, front-desk and walk-in booking; check-in and queue
- Consultations, vitals, diagnoses, prescriptions (printable in Indian scripts)
- Lab orders, report upload and review, patient timeline and health trends
- Consent-based record sharing and an access history patients can read
- Billing, receipts, refunds with approval
- Email and in-app notifications and reminders
- Clinic analytics
- Optional AI assistance that only drafts, with clinic switch and patient consent
- Optional AI agent access with per-person keys
- One-server production setup with HTTPS, backups and alerts

## Changed in the release work
- Invitations and password resets are now emailed
- Limits on sign-in, sign-up and reset requests; security headers; unsafe production settings refused
- Pop-up windows now work from the keyboard (focus stays inside, Escape closes) and a "Skip to content" link
  was added
- `create-super-admin` rejects addresses that sign-in would refuse

## Added after the release candidate
- Edit a clinic: details, address, opening hours, booking rules, deactivate and reactivate
- Bills print the clinic address in postal order
- Front desk can edit a patient's mobile, email, address and emergency contact
- Front desk can invite a patient with a verified email to sign in and see their own records
- The booking screen says when a doctor has no working hours, instead of asking to try another date
- Front desk can verify a patient's email with an emailed code; without a text-message service, verifying a
  mobile is now refused outside development instead of claiming a code was sent

## Upgrading
First production release; no earlier installation to upgrade. See [deployment.md](../deployment.md).
Limits are in [known-issues.md](known-issues.md).
