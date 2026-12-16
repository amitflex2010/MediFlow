# Staff notices (Sprint 18, part 2)

## Decisions
- **No n8n.** The existing background worker already schedules and sends; a second scheduler adds a container
  and licence limits without adding anything needed (user's decision).
- Three notices to a clinic's **admins** (including tenant-wide ones) **and receptionists**, in-app and email.
  Each is switched on per clinic by a clinic admin; all start off. Counts only, never patient details.
  - `new_registrations`: at most hourly, only when there are some.
  - `daily_summary`: once a day from 20:00 clinic time: appointments by outcome and new registrations.
    Nothing on a day with neither.
  - `failed_alert`: at most hourly, patient emails that gave up after all retries. Staff emails are not
    counted, so an alert cannot raise further alerts.
- Appointment reminders, follow-up reminders and lab report notices already exist and are unchanged.

## Data
- `staff_notice_settings(clinic_id, kind, enabled, covered_until)`: the switch and how far it has reported.
  `covered_until` moves in the same transaction as the messages, and each row is locked while it runs, so
  repeated runs and several workers send nothing twice.
- `notifications.patient_id` becomes nullable (staff messages have none); `notifications.failed_at` added.

## Not included
Switches for the existing patient reminders; a chosen summary hour; SMS or chat channels.
