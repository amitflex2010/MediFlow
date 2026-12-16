# Runbooks

For the person running the server. Setup, backup, restore, update and rollback are in
[deployment.md](../deployment.md). `dc` means `docker compose --env-file .env.prod -f docker-compose.prod.yml`.

Start with `dc ps` and `dc logs --since 30m backend worker monitor`.

| Alert or symptom | Check | Do |
|---|---|---|
| "The application is not answering" | `dc ps`; `dc logs backend db` | `dc up -d`. If the database will not start, check disk space, then restore the last backup |
| "The background worker has stopped" | `dc logs worker` | `dc restart worker`. Queued messages are sent when it returns |
| "No backup has succeeded in 26 hours" | `dc logs backup` | Fix the cause (usually disk or permissions), then `dc exec backup sh /deploy/backup.sh once` |
| "Unexpected error(s)" | `dc logs backend` for `unhandled error` | Note the time and what the user was doing; raise it as a bug. Do not paste patient details into the report |
| "The disk is more than 90% full" | `df -h`; size of `BACKUP_DIR` | Move old backups off the server, or lower `KEEP_DAYS`. `docker image prune` removes old images |
| Reminders or notices not arriving | Messages page (failed list); `dc logs worker` | Check the `SMTP_*` values and the mail provider's limits, then retry from the Messages page |
| Invitation or password emails not arriving | `dc logs backend` for `failed`; these are **not** on the Messages page | Fix the `SMTP_*` values. The person then uses "Forgot password?", which also sends a new activation link |
| "Too many requests" for many people | `dc logs backend` for the caller addresses | See the address check in deployment.md |
| Browser shows a certificate warning | `dc logs web` | Check the domain points at this server and ports 80 and 443 are open |
| AI features say unavailable | Is `OPENAI_API_KEY` set? Is the clinic switch on and has the patient allowed it? | Everything else works without AI |

## Accounts
- **Cannot sign in:** five wrong passwords lock the account for 15 minutes. "Forgot password?" emails a new
  link (valid 48 hours) and also unlocks it.
- **Invitation expired:** the person uses "Forgot password?" and gets a new activation link.
- **Staff member leaves:** Users → Suspend. **Lost or shared device:** Users → Sign out everywhere.
- **Platform administrator locked out:** use "Forgot password?". If mail is broken, create another one with
  `dc exec backend python -m app.cli create-super-admin --email ...`.
- **AI agent key exposed:** its owner revokes it on the AI agents page.

## Someone may have seen records they should not have
1. Suspend the account involved and sign it out everywhere.
2. Make a backup now and keep it aside; keep the logs (`dc logs --no-color > incident.log`, stored securely:
   logs can contain personal data and one-time links).
3. Read the Audit log page for who opened or changed what, and when.
4. Tell the clinic's responsible person. Notification duties and deadlines are a legal question: decide
   beforehand who answers it.

## Mistakes in records
Finalised consultations and issued prescriptions cannot be edited: add an addendum or amend. A wrong report is
marked entered in error. Money is corrected with a refund or reversal that an admin approves. Do not change the
database by hand.
