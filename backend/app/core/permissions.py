"""Permission catalogue and role -> permission mapping (enforced by the backend)."""

from enum import StrEnum


class Role(StrEnum):
    SUPER_ADMIN = "super_admin"
    CLINIC_ADMIN = "clinic_admin"
    DOCTOR = "doctor"
    RECEPTIONIST = "receptionist"
    PATIENT = "patient"


class Perm(StrEnum):
    TENANT_MANAGE = "tenant:manage"
    CLINIC_READ = "clinic:read"
    CLINIC_MANAGE = "clinic:manage"
    USER_READ = "user:read"
    USER_MANAGE = "user:manage"
    AUDIT_READ = "audit:read"


PERMISSION_CATALOGUE: dict[Perm, str] = {
    Perm.TENANT_MANAGE: "Create and manage tenants (platform level)",
    Perm.CLINIC_READ: "View clinics the user is a member of",
    Perm.CLINIC_MANAGE: "Create and update clinics",
    Perm.USER_READ: "View users in the tenant",
    Perm.USER_MANAGE: "Create users, assign roles, change status, revoke sessions",
    Perm.AUDIT_READ: "View audit events for the tenant",
}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.SUPER_ADMIN: frozenset({Perm.TENANT_MANAGE, Perm.AUDIT_READ}),
    Role.CLINIC_ADMIN: frozenset(
        {Perm.CLINIC_READ, Perm.CLINIC_MANAGE, Perm.USER_READ, Perm.USER_MANAGE, Perm.AUDIT_READ}
    ),
    Role.DOCTOR: frozenset({Perm.CLINIC_READ}),
    Role.RECEPTIONIST: frozenset({Perm.CLINIC_READ}),
    Role.PATIENT: frozenset(),
}

# Roles that belong to a tenant (need tenant_id); super_admin and patient are tenant-less.
TENANT_ROLES = {Role.CLINIC_ADMIN, Role.DOCTOR, Role.RECEPTIONIST}
# Roles that must be scoped to a specific clinic (clinic_admin may be tenant-wide).
CLINIC_SCOPED_ROLES = {Role.DOCTOR, Role.RECEPTIONIST}
