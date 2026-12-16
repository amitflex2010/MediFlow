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
    LAB_ORDER = "lab:order"  # order tests, review reports and record results
    LAB_CATALOGUE = "lab:catalogue"  # maintain the test catalogue
    REPORT_UPLOAD = "report:upload"  # attach a report file (does not grant reading it)
    PRESCRIBE = "prescription:write"  # draft, review, issue and amend prescriptions
    MEDICINE_MANAGE = "medicine:manage"  # maintain the medicine catalogue
    CLINICAL_WRITE = "clinical:write"  # document consultations, vitals and clinical items
    SPECIALIZATION_GLOBAL = "specialization:global"  # platform-wide specialisation catalogue
    DOCTOR_READ = "doctor:read"  # public profile of doctors at the user's clinics
    DOCTOR_MANAGE = "doctor:manage"  # create/update doctors, associations, verification
    DOCTOR_SELF = "doctor:self"  # a doctor maintains their own profile
    SCHEDULE_READ = "schedule:read"  # schedules and availability at the user's clinics
    SCHEDULE_MANAGE = "schedule:manage"  # manage any doctor's schedule in the tenant
    SCHEDULE_SELF = "schedule:self"  # a doctor manages their own schedule and leave
    BOOKING_RESERVE = "booking:reserve"  # hold/confirm/release slots for patients
    APPOINTMENT_READ = "appointment:read"  # appointments at the user's clinics (doctors: their own)
    APPOINTMENT_MANAGE = "appointment:manage"  # book, cancel, reschedule and run the front-desk lifecycle
    APPOINTMENT_CONSULT = "appointment:consult"  # a doctor starts/completes their own consultations
    QUEUE_PRIORITY = "queue:priority"  # move a patient ahead in the queue (reason required, audited)
    APPOINTMENT_SELF = "appointment:self"  # a patient books and manages appointments for own profiles
    PATIENT_SELF = "patient:self"  # manage own and dependents' profiles
    BILLING_MANAGE = "billing:manage"  # invoices, payments, refund requests at the user's clinics
    BILLING_ADMIN = "billing:admin"  # price list, discounts, cancellations, refund approval

    NOTIFY_MANAGE = "notification:manage"  # templates, announcements, delivery log

    ANALYTICS_CLINIC = "analytics:clinic"  # clinic figures, money and health limits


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
    Perm.LAB_ORDER: "Order tests, review reports and record results",
    Perm.LAB_CATALOGUE: "Maintain the test catalogue",
    Perm.REPORT_UPLOAD: "Upload a patient report file",
    Perm.PRESCRIBE: "Draft, review, issue and amend prescriptions",
    Perm.MEDICINE_MANAGE: "Maintain the medicine catalogue",
    Perm.CLINICAL_WRITE: "Document consultations, vitals, allergies, conditions and medications",
    Perm.SPECIALIZATION_GLOBAL: "Manage the platform-wide specialisation catalogue",
    Perm.DOCTOR_READ: "View doctor profiles, specialisations and fees at the user's clinics",
    Perm.DOCTOR_MANAGE: "Create doctors, manage clinic associations, fees and verification",
    Perm.DOCTOR_SELF: "Maintain own professional profile and documents",
    Perm.SCHEDULE_READ: "View doctor schedules and availability at the user's clinics",
    Perm.SCHEDULE_MANAGE: "Create and change doctor schedules, leave and clinic closures",
    Perm.SCHEDULE_SELF: "Manage own schedule, leave and blocked time",
    Perm.BOOKING_RESERVE: "Hold, confirm and release appointment slots",
    Perm.APPOINTMENT_READ: "View appointments at the user's clinics",
    Perm.APPOINTMENT_MANAGE: "Book, cancel, reschedule and progress appointments at the user's clinics",
    Perm.APPOINTMENT_CONSULT: "Start and complete own consultations",
    Perm.QUEUE_PRIORITY: "Mark a patient as priority in the waiting queue",
    Perm.APPOINTMENT_SELF: "Book and manage appointments for own and family profiles",
    Perm.PATIENT_SELF: "Manage own profile, family members and clinic registrations",
    Perm.BILLING_MANAGE: "Raise invoices, record payments and request refunds",
    Perm.BILLING_ADMIN: "Maintain the price list, give discounts, cancel invoices and approve refunds",
    Perm.NOTIFY_MANAGE: "Edit message templates, send announcements and see delivery",
    Perm.ANALYTICS_CLINIC: "See clinic reports and set the limits that flag readings",
}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.SUPER_ADMIN: frozenset(
        {
            Perm.TENANT_MANAGE,
            Perm.AUDIT_READ,
            Perm.SPECIALIZATION_GLOBAL,
            Perm.MEDICINE_MANAGE,
            Perm.LAB_CATALOGUE,
        }
    ),
    Role.CLINIC_ADMIN: frozenset(
        {
            Perm.CLINIC_READ,
            Perm.CLINIC_MANAGE,
            Perm.USER_READ,
            Perm.USER_MANAGE,
            Perm.MEDICINE_MANAGE,
            Perm.LAB_CATALOGUE,
            Perm.REPORT_UPLOAD,
            Perm.AUDIT_READ,
            Perm.PATIENT_READ,
            Perm.PATIENT_REGISTER,
            Perm.DOCTOR_READ,
            Perm.DOCTOR_MANAGE,
            Perm.SCHEDULE_READ,
            Perm.SCHEDULE_MANAGE,
            Perm.BOOKING_RESERVE,
            Perm.APPOINTMENT_READ,
            Perm.APPOINTMENT_MANAGE,
            Perm.QUEUE_PRIORITY,
            Perm.BILLING_MANAGE,
            Perm.BILLING_ADMIN,
            Perm.NOTIFY_MANAGE,
            Perm.ANALYTICS_CLINIC,
        }
    ),
    Role.DOCTOR: frozenset(
        {
            Perm.CLINIC_READ,
            Perm.PATIENT_READ,
            Perm.CLINICAL_READ,
            Perm.CLINICAL_WRITE,
            Perm.PRESCRIBE,
            Perm.LAB_ORDER,
            Perm.REPORT_UPLOAD,
            Perm.DOCTOR_READ,
            Perm.DOCTOR_SELF,
            Perm.SCHEDULE_READ,
            Perm.SCHEDULE_SELF,
            Perm.APPOINTMENT_READ,
            Perm.APPOINTMENT_CONSULT,
            Perm.QUEUE_PRIORITY,
        }
    ),
    Role.RECEPTIONIST: frozenset(
        {
            Perm.CLINIC_READ,
            Perm.PATIENT_READ,
            Perm.PATIENT_REGISTER,
            Perm.REPORT_UPLOAD,
            Perm.DOCTOR_READ,
            Perm.SCHEDULE_READ,
            Perm.BOOKING_RESERVE,
            Perm.APPOINTMENT_READ,
            Perm.APPOINTMENT_MANAGE,
            Perm.BILLING_MANAGE,
        }
    ),
    Role.PATIENT: frozenset({Perm.PATIENT_SELF, Perm.APPOINTMENT_SELF}),
}

# Roles that belong to a tenant (need tenant_id); super_admin and patient are tenant-less.
TENANT_ROLES = {Role.CLINIC_ADMIN, Role.DOCTOR, Role.RECEPTIONIST}
# Roles that must be scoped to a specific clinic (clinic_admin may be tenant-wide).
CLINIC_SCOPED_ROLES = {Role.DOCTOR, Role.RECEPTIONIST}
