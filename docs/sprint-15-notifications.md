# Sprint 15: notifications and reminders

Design: `docs/superpowers/specs/2026-12-16-notifications-design.md`. Email and in-app only; SMS and WhatsApp are
not included.

## Running it
`docker compose up` now also starts `worker` (sends the queue every 10 seconds) and `mailpit` (catches all mail;
nothing leaves the machine). Read the mail at `http://localhost:8025`, or set `MAILPIT_PORT` in `.env` if that port
is taken. For a real mail server set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_STARTTLS`,
`SMTP_FROM` and `APP_URL` on both `backend` and `worker`.

## What is sent
| Event | Email | In-app |
|---|---|---|
| Booking requested or confirmed, moved, cancelled | yes | yes |
| Reminder, 24 hours before | yes | yes |
| Checked in, called from the queue | | yes |
| Missed appointment (clinic turns it on) | yes | yes |
| Prescription ready, report ready, payment receipt, follow-up due | yes | yes |
| Clinic announcement | yes | yes |

Email verification codes also go over SMTP. Mobile codes are still only logged.

## Rules
- Queued in the same transaction as the event, inside a savepoint: a fault in messaging never undoes the booking
  or payment. Such a fault is logged and that message is lost.
- One message per event, recipient and channel.
- Retries after 1, 5, 30, 120 and 720 minutes, then `failed`. Delivery is at least once.
- Children aged 18 or more: prescription, report and follow-up messages go only to the child's own email.
- Clinic admins reword templates, send announcements (once per family) and retry failures under **Messages**.

## Not included
SMS, WhatsApp, staff notifications, bounce or open tracking, quiet hours, unsubscribe links in emails (patients
turn email off in the app; walk-ins without an account have to ask the clinic, which cannot yet switch it off).
