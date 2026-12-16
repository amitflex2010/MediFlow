# Notifications and reminders (Sprint 15)

## Intent
Patients hear about their bookings and about things waiting for them, without a message ever breaking the action
that caused it. Clinic admins can see what was sent and what failed.

## Approaches
1. **Outbox table in PostgreSQL plus a worker process** (chosen): the message is written in the same transaction
   as the event; a worker sends it. No new infrastructure.
2. Celery with Redis: more scalable, two more services to run, and the event and the queue can disagree.
3. Send inside the request: simplest, but a slow or broken mail server slows or breaks bookings.

## Decisions
- Channels: email (SMTP; Mailpit in development) and in-app. **No SMS or WhatsApp** (user decision). Mobile
  verification codes stay log-only.
- Events: booking requested/confirmed, rescheduled, cancelled, reminder 24 hours before, checked in and called
  (in-app only), no-show follow-up (off unless the clinic turns it on), prescription ready, report ready (uploaded
  by the clinic), payment receipt, follow-up due (the day before, from 09:00 clinic time, unless already booked),
  clinic announcements.
- No message names a diagnosis, medicine or test.
- One message per event, recipient and channel (unique key).
- Retries after 1, 5, 30, 120 and 720 minutes, then `failed`; an admin can retry. Delivery is at least once.
- A pending reminder is dropped if the visit was cancelled or moved.
- Account holders receive family members' messages. For a child aged 18 or more, prescription, report and
  follow-up messages go only to the child's own email, if it differs from the account's.
- Patients can turn email off; in-app is always on. Walk-ins without an account get email only.
- Clinic admins reword templates (fixed placeholders), send announcements, and see the delivery log.
  Reception and doctors have no access to these.

## Not included
SMS, WhatsApp, staff notifications, attachments, delivery receipts from the mail provider, quiet hours.
