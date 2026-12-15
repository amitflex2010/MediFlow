# Sprint 2: tenants, clinics and access

## Business assumptions (confirm; change before Sprint 4/5 if wrong)
- A **branch is a clinic**: a tenant has many clinics, each configured independently.
- Staff emails are globally unique (one platform identity per email).
- Super admins have no tenant and cannot read tenant data (users, clinics) through tenant APIs; they manage tenants and clinics via `/platform/*`.
- Only **tenant-wide** clinic admins manage users. Clinic-scoped admins can edit only their own clinics.
- Doctors and receptionists must be assigned to at least one clinic.
- Patients are tenant-less global identities (Sprint 3); the role exists, with no permissions yet.

## Security model
- Passwords: argon2id. Strength: 10+ chars, letters and digits.
- Access token: JWT, 15 min, carries `ver`. User status, tenant status and `ver` are re-checked from the DB on every request, so suspension, role change and "sign out everywhere" take effect immediately.
- Refresh token: opaque, stored hashed, rotated on use, delivered as an httpOnly SameSite=Lax cookie scoped to `/api/v1/auth`. Replaying an old rotated token after a 10 s grace window revokes the whole token family.
- Lockout: 5 failed logins lock the account for 15 min; responses are identical for unknown email, wrong password and locked account.
- Activation and password-reset tokens are single use and expire after 48 h. In development the API returns them in the response (no email provider until Sprint 15); outside development it never does.
- `JWT_SECRET` must be a strong value when `ENVIRONMENT` is not `development` (startup fails otherwise).
- Cross-tenant ids return 404 (same as non-existent), never 403.
- `audit_events` is append-only (DB trigger blocks UPDATE/DELETE).

## Operations
- `SUPER_ADMIN_PASSWORD=... python -m app.cli create-super-admin --email you@example.com`
- `python -m app.cli seed-demo` creates two demo tenants (two clinics each, doctor and receptionist). Password printed by the command.
- Backend tests use a separate `mediflow_test` database: set `TEST_DATABASE_URL` (CI does this).
