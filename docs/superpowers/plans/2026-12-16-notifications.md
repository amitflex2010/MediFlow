# Notifications Implementation Plan

**Goal:** email and in-app notifications with reminders, retries and a delivery log.
**Spec:** `docs/superpowers/specs/2026-12-16-notifications-design.md`
**Execution:** native, in this session.

## Review Focus
- A notification error must leave the booking, prescription, report or payment intact (savepoint).
- The same event or scheduler pass twice creates one message.
- Cancelled or moved visits get no stale reminder.
- Adult children's clinical messages never reach the account holder.
- Another organisation cannot read the log, retry, or edit templates.

## Tasks
- [ ] 1. `modules/notifications/{models,templates,service,delivery}.py`, migration 0014, config, permission.
- [ ] 2. Emit from appointments, queue, prescriptions, labs, billing; email verification codes.
- [ ] 3. `api/notifications.py`, `worker.py`, Mailpit and worker in `docker-compose.yml`.
- [ ] 4. `tests/test_notifications.py`.
- [ ] 5. Patient "Notifications" page and unread count; admin "Messages" page.
- [ ] 6. Docs, README, full verification, browser and Mailpit check.
