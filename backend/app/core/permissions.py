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
    PATIENT_READ = "patient:read"  # demographics of patients registered at the clinic
    PATIENT_REGISTER = "patient:register"  # register/update patients at the clinic
    CLINICAL_READ = "clinical:read"  # health profile and, later, clinical records
    PATIENT_SELF = "patient:self"  # manage own and dependents' profiles


PERMISSION_CATALOGUE: dict[Perm, str] = {
    Perm.TENANT_MANAGE: "Create and manage tenants (platform level)",
    Perm.CLINIC_READ: "View clinics the user is a member of",
    Perm.CLINIC_MANAGE: "Create and update clinics",
    Perm.USER_READ: "View users in the tenant",
    Perm.USER_MANAGE: "Create users, assign roles, change status, revoke sessions",
    Perm.AUDIT_READ: "View audit events for the tenant",
    Perm.PATIENT_READ: "Search and view patients registered at the user's clinics",
    Perm.PATIENT_REGISTER: "Register patients at a clinic and update their contact details",
    Perm.CLINICAL_READ: "View patient health profile and clinical records",
    Perm.PATIENT_SELF: "Manage own profile, family members and clinic registrations",
}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.SUPER_ADMIN: frozenset({Perm.TENANT_MANAGE, Perm.AUDIT_READ}),
    Role.CLINIC_ADMIN: frozenset(
        {
            Perm.CLINIC_READ,
            Perm.CLINIC_MANAGE,
            Perm.USER_READ,
            Perm.USER_MANAGE,
            Perm.AUDIT_READ,
            Perm.PATIENT_READ,
            Perm.PATIENT_REGISTER,
        }
    ),
    Role.DOCTOR: frozenset({Perm.CLINIC_READ, Perm.PATIENT_READ, Perm.CLINICAL_READ}),
    Role.RECEPTIONIST: frozenset({Perm.CLINIC_READ, Perm.PATIENT_READ, Perm.PATIENT_REGISTER}),
    Role.PATIENT: frozenset({Perm.PATIENT_SELF}),
}

# Roles that belong to a tenant (need tenant_id); super_admin and patient are tenant-less.
TENANT_ROLES = {Role.CLINIC_ADMIN, Role.DOCTOR, Role.RECEPTIONIST}
# Roles that must be scoped to a specific clinic (clinic_admin may be tenant-wide).
CLINIC_SCOPED_ROLES = {Role.DOCTOR, Role.RECEPTIONIST}
