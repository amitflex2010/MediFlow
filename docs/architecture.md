# Architecture foundations (Sprint 1)

## Portals (one React app, role-aware navigation)
Super Admin, Clinic Admin, Doctor, Receptionist, Patient. The frontend nav is a convenience only;
the backend enforces all access (tenant, clinic, role, resource).

## Backend modules (`backend/app/modules/`)
Owners of capabilities, added per sprint: `tenants`, `identity` (users/auth/roles), `patients`,
`doctors`, `scheduling`, `appointments`, `frontdesk`, `clinical` (consultations), `prescriptions`,
`labs`, `records`, `billing`, `notifications`, `analytics`. Modules talk through service functions,
not by importing each other's tables.

## Conventions
- IDs: UUID. Timestamps: timezone-aware UTC (`timestamptz`). Statuses: lowercase snake_case strings.
- Every tenant-owned table carries `tenant_id` (and `clinic_id` where clinic-scoped) from Sprint 2.
- Error envelope: `{"error": {"code", "message", "details"}}`.
- Audit history is stored in dedicated tables (Sprint 2), never in application logs.
- Redis/worker services are added when first needed (notifications, Sprint 15).
