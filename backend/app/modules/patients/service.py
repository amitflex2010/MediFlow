import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from app import localtime
from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.otp import get_sender
from app.core.permissions import Role
from app.core.security import hash_password, password_is_strong
from app.modules.audit import service as audit
from app.modules.identity import service as identity
from app.modules.identity.models import Membership, OneTimeToken, User
from app.modules.patients import matching
from app.modules.patients.models import (
    ClinicRegistration,
    OtpChallenge,
    Patient,
)
from app.modules.patients.schemas import (
    DependentCreate,
    LookupIn,
    MaskedMatch,
    PatientFields,
    PatientOut,
    PatientRegister,
    PatientSearchHit,
    PatientUpdate,
    StaffPatientCreate,
    StaffPatientOut,
    StaffUpdate,
)
from app.modules.tenants.models import Clinic

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alike characters
OTP_TTL_MINUTES = 10
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 30


def _now() -> datetime:
    return datetime.now(UTC)


def age_on(dob: date, today: date | None = None) -> int:
    t = today or localtime.today()
    return t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))


# ---------------- presentation ----------------


def missing_fields(p: Patient) -> list[str]:
    """What the front desk should still collect (drives the 'complete registration' prompt)."""
    checks = {
        "mobile": bool(p.mobile),
        "address": bool(p.address.get("line1") and p.address.get("city")),
        "emergency_contact": bool(p.emergency_contact.get("name")),
    }
    return [k for k, ok in checks.items() if not ok]


def _complete(p: Patient) -> bool:
    return not missing_fields(p)


def owner_out(p: Patient) -> PatientOut:
    return PatientOut(
        id=p.id,
        patient_number=p.patient_number,
        relationship=p.relationship,
        first_name=p.first_name,
        last_name=p.last_name,
        date_of_birth=p.date_of_birth,
        gender=p.gender,
        mobile=p.mobile,
        email=p.email,
        address=p.address,
        emergency_contact=p.emergency_contact,
        blood_group=p.blood_group,
        health_profile=p.health_profile,
        mobile_verified=p.mobile_verified_at is not None,
        email_verified=p.email_verified_at is not None,
        is_minor=age_on(p.date_of_birth) < 18,
        profile_complete=_complete(p),
        records_open=records_open(p),
    )


def staff_out(p: Patient, reg: ClinicRegistration, include_health: bool) -> StaffPatientOut:
    return StaffPatientOut(
        id=p.id,
        patient_number=p.patient_number,
        clinic_patient_number=reg.clinic_patient_number,
        first_name=p.first_name,
        last_name=p.last_name,
        date_of_birth=p.date_of_birth,
        gender=p.gender,
        mobile=p.mobile,
        email=p.email,
        address=p.address,
        emergency_contact=p.emergency_contact,
        mobile_verified=p.mobile_verified_at is not None,
        email_verified=p.email_verified_at is not None,
        login=_login_state(p),
        is_minor=age_on(p.date_of_birth) < 18,
        missing_fields=missing_fields(p),
        blood_group=p.blood_group if include_health else None,
        health_profile=p.health_profile if include_health else None,
    )


def _login_state(p: Patient) -> Literal["none", "invited", "active"]:
    """none | invited | active: whether this patient can sign in to see their own records."""
    session = object_session(p)
    owner = session.get(User, p.owner_user_id) if session and p.owner_user_id else None
    if owner is None:
        return "none"
    return "invited" if owner.status == "pending" else "active"


def _masked(c: Patient) -> MaskedMatch:
    return MaskedMatch(
        patient_id=c.id,
        patient_number=c.patient_number,
        name_masked=matching.mask_name(c.first_name, c.last_name),
        birth_year=c.date_of_birth.year,
        mobile_masked=matching.mask_mobile(c.mobile),
    )


# ---------------- identity ----------------


def _new_patient(db: Session, owner: uuid.UUID | None, relationship: str, f: PatientFields) -> Patient:
    for _ in range(5):
        number = "MFP-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
        patient = Patient(
            patient_number=number,
            owner_user_id=owner,
            relationship=relationship,
            first_name=f.first_name.strip(),
            last_name=(f.last_name or "").strip() or None,
            date_of_birth=f.date_of_birth,
            gender=f.gender,
            mobile=f.mobile,
            email=f.email.lower() if f.email else None,
            address=f.address.model_dump(mode="json"),
            emergency_contact=f.emergency_contact.model_dump(mode="json"),
            blood_group=f.blood_group,
            health_profile=f.health_profile.model_dump(mode="json", exclude_none=True),
        )
        try:
            with db.begin_nested():
                db.add(patient)
                db.flush()
            return patient
        except IntegrityError:
            continue  # patient_number collision: retry with a new number
    raise AppError(500, "number_generation_failed", "Could not allocate a patient number")


def register_patient_account(db: Session, data: PatientRegister) -> tuple[User, Patient]:
    if not password_is_strong(data.password):
        raise AppError(422, "weak_password", "Password needs 10+ characters with letters and digits")
    email = data.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and not _is_withdrawn_invite(db, user):
        raise AppError(409, "email_in_use", "An account with this email already exists")
    if user is None:
        user = User(tenant_id=None, email=email, full_name="")
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, clinic_id=None, role=Role.PATIENT))
    user.full_name = f"{data.first_name} {data.last_name or ''}".strip()
    user.status = "active"
    user.password_hash = hash_password(data.password)
    db.flush()
    patient = _new_patient(db, user.id, "self", data)
    audit.record(
        db,
        action="patient.self_register",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=user.id,
    )
    db.commit()
    return user, patient


def list_own(db: Session, user: User) -> list[Patient]:
    return list(
        db.scalars(
            select(Patient)
            .where(Patient.owner_user_id == user.id)
            .order_by((Patient.relationship != "self"), Patient.first_name)
        )
    )


def get_own(db: Session, user: User, patient_id: uuid.UUID) -> Patient:
    p = db.scalar(select(Patient).where(Patient.id == patient_id, Patient.owner_user_id == user.id))
    if p is None:
        raise not_found("Patient profile")  # same answer for someone else's profile
    return p


def records_open(p: Patient) -> bool:
    """Whether the account owner may still see this profile's medical records. A child's records
    close to the parent at 18; booking for them stays possible."""
    return not (p.relationship == "child" and age_on(p.date_of_birth) >= 18)


def ensure_records(p: Patient) -> Patient:
    if not records_open(p):
        raise AppError(
            403,
            "adult_dependant",
            "This person is now an adult, so their medical records are no longer shown here. "
            "They can get them from the clinic.",
        )
    return p


def get_records(db: Session, user: User, patient_id: uuid.UUID) -> Patient:
    """An own profile whose medical records the account may use."""
    return ensure_records(get_own(db, user, patient_id))


def _dup_error_for_patient_side(cands: list[matching.Candidate], user: User, confirm: bool) -> None:
    """Never reveal other accounts' profiles to a patient; own profiles may be named."""
    for c in cands:
        if not c.strong and confirm:
            continue
        if c.patient.owner_user_id == user.id:
            raise AppError(
                409,
                "duplicate_patient",
                "This person is already in your family profiles",
                {"existing_patient_id": str(c.patient.id)},
            )
        if c.strong:
            raise AppError(
                409,
                "duplicate_patient",
                "A matching profile may already exist. Please contact the clinic to link it.",
            )
        raise AppError(
            409,
            "possible_duplicate",
            "A similar profile exists. Confirm this is a different person to continue.",
        )


def add_dependent(db: Session, user: User, data: DependentCreate) -> Patient:
    cands = matching.find_candidates(
        db,
        first_name=data.first_name,
        last_name=data.last_name,
        dob=data.date_of_birth,
        mobile=data.mobile,
    )
    _dup_error_for_patient_side(cands, user, data.confirm_distinct)
    patient = _new_patient(db, user.id, data.relationship, data)
    audit.record(
        db,
        action="patient.dependent_add",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=user.id,
        details={"relationship": data.relationship},
    )
    db.commit()
    return patient


def update_own(db: Session, user: User, patient_id: uuid.UUID, data: PatientUpdate) -> Patient:
    p = get_own(db, user, patient_id)
    changes = data.model_dump(exclude_unset=True, mode="json")
    if data.date_of_birth and data.date_of_birth != p.date_of_birth:
        ensure_records(p)  # otherwise a younger birth date would reopen a grown child's records
    _apply(p, changes)
    audit.record(
        db,
        action="patient.update",
        resource_type="patient",
        resource_id=p.id,
        actor_user_id=user.id,
        details={"fields": sorted(changes)},
    )
    db.commit()
    return p


def _apply(p: Patient, changes: dict) -> None:
    for k, v in changes.items():
        if v is None and k in {"first_name", "date_of_birth", "gender"}:
            continue
        if k == "mobile" and v != p.mobile:
            p.mobile_verified_at = None
        if k == "email":
            v = v.lower() if v else v
            if v != p.email:
                p.email_verified_at = None
        if k == "date_of_birth" and isinstance(v, str):
            v = date.fromisoformat(v)
        if k == "health_profile" and isinstance(v, dict):
            v = {a: b for a, b in v.items() if b is not None}
        setattr(p, k, v)


# ---------------- clinic registration ----------------


def _next_clinic_number(db: Session, clinic: Clinic) -> str:
    n = db.execute(
        text(
            "INSERT INTO clinic_patient_counters (clinic_id, last_value) VALUES (:c, 1) "
            "ON CONFLICT (clinic_id) DO UPDATE "
            "SET last_value = clinic_patient_counters.last_value + 1 RETURNING last_value"
        ),
        {"c": clinic.id},
    ).scalar_one()
    return f"{clinic.code}-{n:06d}"


def register_at_clinic(
    db: Session,
    clinic: Clinic,
    patient: Patient,
    *,
    source: str,
    actor_id: uuid.UUID | None,
    data: dict | None = None,
) -> tuple[ClinicRegistration, bool]:
    """Idempotent: returns (registration, created)."""
    existing = db.scalar(
        select(ClinicRegistration).where(
            ClinicRegistration.clinic_id == clinic.id, ClinicRegistration.patient_id == patient.id
        )
    )
    if existing:
        return existing, False
    if clinic.status != "active":
        raise AppError(409, "clinic_inactive", "This clinic is not accepting registrations")
    reg = ClinicRegistration(
        tenant_id=clinic.tenant_id,
        clinic_id=clinic.id,
        patient_id=patient.id,
        clinic_patient_number=_next_clinic_number(db, clinic),
        source=source,
        registered_by_user_id=actor_id,
        data=data or {},
    )
    db.add(reg)
    audit.record(
        db,
        action="patient.clinic_register",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=actor_id,
        tenant_id=clinic.tenant_id,
        details={
            "clinic_id": str(clinic.id),
            "source": source,
            "clinic_patient_number": reg.clinic_patient_number,
        },
    )
    return reg, True


def own_clinics(db: Session, user: User, patient_id: uuid.UUID) -> list[tuple[Clinic, str | None]]:
    patient = get_own(db, user, patient_id)
    mine = set(
        db.scalars(select(ClinicRegistration.clinic_id).where(ClinicRegistration.patient_id == patient.id))
    )
    return [(c, city) for c, city in clinic_directory(db) if c.id in mine]


def self_register_at_clinic(
    db: Session, user: User, patient_id: uuid.UUID, clinic_id: uuid.UUID, data: dict
) -> tuple[ClinicRegistration, bool]:
    patient = get_own(db, user, patient_id)
    clinic = db.scalar(select(Clinic).where(Clinic.id == clinic_id, Clinic.status == "active"))
    if clinic is None:
        raise not_found("Clinic")
    reg, created = register_at_clinic(db, clinic, patient, source="self", actor_id=user.id, data=data)
    db.commit()
    return reg, created


def clinic_directory(db: Session) -> list[tuple[Clinic, str | None]]:
    from app.modules.tenants.models import Tenant

    rows = db.execute(
        select(Clinic)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .where(Clinic.status == "active", Tenant.status == "active")
        .order_by(Clinic.name)
    ).scalars()
    return [(c, (c.address or {}).get("city")) for c in rows]


# ---------------- staff operations (caller has verified clinic access) ----------------


def staff_create(
    db: Session, clinic: Clinic, actor: User, data: StaffPatientCreate
) -> tuple[Patient, ClinicRegistration]:
    cands = matching.find_candidates(
        db,
        first_name=data.first_name,
        last_name=data.last_name,
        dob=data.date_of_birth,
        mobile=data.mobile,
    )
    blocking = [c for c in cands if c.strong or not data.confirm_distinct]
    if blocking:
        strong = any(c.strong for c in blocking)
        raise AppError(
            409,
            "duplicate_patient" if strong else "possible_duplicate",
            "This patient may already exist. Look them up and register the existing profile."
            if strong
            else "A similar patient exists. Confirm this is a different person to continue.",
            [m.model_dump(mode="json") for m in (_masked(c.patient) for c in blocking)],
        )
    patient = _new_patient(db, None, "self", data)
    patient.relationship = "self"
    reg, _ = register_at_clinic(
        db, clinic, patient, source="staff", actor_id=actor.id, data=data.registration_data
    )
    audit.record(
        db,
        action="patient.staff_create",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=actor.id,
        tenant_id=clinic.tenant_id,
        details={"clinic_id": str(clinic.id), "confirmed_distinct": data.confirm_distinct},
    )
    db.commit()
    return patient, reg


def lookup_global(db: Session, clinic: Clinic, actor: User, q: LookupIn) -> list[MaskedMatch]:
    """Exact-identifier lookup only: a patient number, or mobile + date of birth together."""
    stmt = None
    if q.patient_number:
        stmt = select(Patient).where(Patient.patient_number == q.patient_number.strip().upper())
    elif q.mobile and q.date_of_birth:
        stmt = select(Patient).where(Patient.mobile == q.mobile, Patient.date_of_birth == q.date_of_birth)
    if stmt is None:
        raise AppError(
            422,
            "insufficient_identifiers",
            "Provide a patient number, or both mobile number and date of birth",
        )
    found = list(db.scalars(stmt.limit(10)))
    audit.record(
        db,
        action="patient.lookup",
        resource_type="patient",
        actor_user_id=actor.id,
        tenant_id=clinic.tenant_id,
        details={
            "clinic_id": str(clinic.id),
            "by": "number" if q.patient_number else "mobile_dob",
            "results": len(found),
        },
    )
    db.commit()
    return [_masked(p) for p in found]


def register_existing(
    db: Session, clinic: Clinic, actor: User, patient_id: uuid.UUID, data: dict
) -> tuple[Patient, ClinicRegistration, bool]:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise not_found("Patient")
    reg, created = register_at_clinic(db, clinic, patient, source="staff", actor_id=actor.id, data=data)
    db.commit()
    return patient, reg, created


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


def search(db: Session, clinic_id: uuid.UUID, q: str, limit: int = 25) -> list[PatientSearchHit]:
    q = q.strip()
    if len(q) < 3:
        raise AppError(422, "query_too_short", "Enter at least 3 characters")
    stmt = (
        select(Patient, ClinicRegistration)
        .join(ClinicRegistration, ClinicRegistration.patient_id == Patient.id)
        .where(ClinicRegistration.clinic_id == clinic_id, ClinicRegistration.status == "active")
    )
    digits = "".join(ch for ch in q if ch.isdigit())
    conds = [
        Patient.patient_number == q.upper(),
        ClinicRegistration.clinic_patient_number == q.upper(),
    ]
    if len(digits) >= 6 and len(digits) >= len(q.replace("+", "").replace(" ", "")) - 1:
        conds.append(Patient.mobile.like("%" + digits))
    like = "%" + _escape_like(q.lower()) + "%"
    conds.append(
        func.lower(func.concat(Patient.first_name, " ", func.coalesce(Patient.last_name, ""))).like(
            like, escape="\\"
        )
    )
    rows = db.execute(stmt.where(or_(*conds)).order_by(Patient.first_name).limit(min(limit, 50))).all()
    return [
        PatientSearchHit(
            id=p.id,
            patient_number=p.patient_number,
            clinic_patient_number=r.clinic_patient_number,
            name=f"{p.first_name} {p.last_name or ''}".strip(),
            gender=p.gender,
            age=age_on(p.date_of_birth),
            mobile_masked=matching.mask_mobile(p.mobile),
        )
        for p, r in rows
    ]


def get_registered(db: Session, clinic: Clinic, patient_id: uuid.UUID) -> tuple[Patient, ClinicRegistration]:
    row = db.execute(
        select(Patient, ClinicRegistration)
        .join(ClinicRegistration, ClinicRegistration.patient_id == Patient.id)
        .where(Patient.id == patient_id, ClinicRegistration.clinic_id == clinic.id)
    ).first()
    if row is None:
        raise not_found("Patient")
    return row[0], row[1]


def staff_update(
    db: Session, clinic: Clinic, actor: User, patient_id: uuid.UUID, data: StaffUpdate
) -> tuple[Patient, ClinicRegistration]:
    p, reg = get_registered(db, clinic, patient_id)
    changes = data.model_dump(exclude_unset=True, mode="json")
    before = p.email
    _apply(p, changes)
    if p.email != before:
        _withdraw_invite(db, p)
    audit.record(
        db,
        action="patient.staff_update",
        resource_type="patient",
        resource_id=p.id,
        actor_user_id=actor.id,
        tenant_id=clinic.tenant_id,
        details={"clinic_id": str(clinic.id), "fields": sorted(changes)},
    )
    db.commit()
    return p, reg


# ---------------- patient sign-in ----------------


def _end_activation_links(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(OneTimeToken)
        .where(OneTimeToken.user_id == user_id, OneTimeToken.used_at.is_(None))
        .values(used_at=_now())
    )


def _withdraw_invite(db: Session, p: Patient) -> None:
    """An invitation not yet used went to the old address, so it must stop working."""
    owner = db.get(User, p.owner_user_id) if p.owner_user_id else None
    if owner is None or owner.status != "pending":
        return
    _end_activation_links(db, owner.id)
    owner.status = "inactive"
    p.owner_user_id = None


def _is_withdrawn_invite(db: Session, user: User) -> bool:
    """A never-used patient account left behind when an email was corrected; safe to use again."""
    roles = set(db.scalars(select(Membership.role).where(Membership.user_id == user.id)))
    owns = db.scalar(select(Patient.id).where(Patient.owner_user_id == user.id).limit(1))
    never_used = user.status == "inactive" and user.password_hash is None
    return never_used and roles == {Role.PATIENT} and owns is None


def invite_to_login(
    db: Session, clinic: Clinic, actor: User, patient_id: uuid.UUID
) -> tuple[Patient, ClinicRegistration, str]:
    """Gives a patient registered at the desk their own sign-in. Returns the activation token to email;
    the desk never sees it or the password."""
    p, reg = get_registered(db, clinic, patient_id)
    if age_on(p.date_of_birth) < 18:
        raise AppError(422, "minor_patient", "A child is added by a parent from the parent's own account")
    if not p.email or p.email_verified_at is None:
        raise AppError(422, "email_not_verified", "Verify the patient's email first")
    elsewhere = db.scalar(
        select(ClinicRegistration.id)
        .join(Clinic, Clinic.id == ClinicRegistration.clinic_id)
        .where(ClinicRegistration.patient_id == p.id, Clinic.tenant_id != clinic.tenant_id)
        .limit(1)
    )
    if elsewhere:  # one organisation must not open records held by another
        raise AppError(
            409,
            "registered_elsewhere",
            "This patient is also registered elsewhere and cannot be invited here",
        )

    user = db.get(User, p.owner_user_id) if p.owner_user_id else None
    if user is not None and user.status != "pending":
        raise AppError(409, "already_has_login", "This patient can already sign in")
    if user is None:
        user = db.scalar(select(User).where(User.email == p.email))
        if user is not None and not _is_withdrawn_invite(db, user):
            raise AppError(409, "email_in_use", "Another account already uses this email")
        if user is None:
            name = f"{p.first_name} {p.last_name or ''}".strip()
            user = User(tenant_id=None, email=p.email, full_name=name, status="pending")
            db.add(user)
            db.flush()
            db.add(Membership(user_id=user.id, clinic_id=None, role=Role.PATIENT))
        user.status = "pending"
        p.owner_user_id = user.id
        p.relationship = "self"
    _end_activation_links(db, user.id)  # only the newest link works
    token = identity.create_one_time_token(db, user, "activation")
    audit.record(
        db,
        action="patient.login_invite",
        resource_type="patient",
        resource_id=p.id,
        actor_user_id=actor.id,
        tenant_id=clinic.tenant_id,
        details={"clinic_id": str(clinic.id)},
    )
    db.commit()
    return p, reg, token


# ---------------- OTP verification ----------------


def _code_hash(patient_id: uuid.UUID, channel: str, code: str) -> str:
    key = get_settings().jwt_secret.encode()
    return hmac.new(key, f"{patient_id}:{channel}:{code}".encode(), hashlib.sha256).hexdigest()


def _destination(p: Patient, channel: str) -> str:
    dest = p.mobile if channel == "mobile" else p.email
    if not dest:
        raise AppError(422, "no_contact", f"Add a {channel} contact before verifying it")
    return dest


def request_otp(db: Session, user: User, patient_id: uuid.UUID, channel: str) -> str:
    return _request_otp(db, get_own(db, user, patient_id), channel)


def _request_otp(db: Session, p: Patient, channel: str) -> str:
    dest = _destination(p, channel)
    recent = db.scalar(
        select(OtpChallenge.id).where(
            OtpChallenge.patient_id == p.id,
            OtpChallenge.channel == channel,
            OtpChallenge.created_at > _now() - timedelta(seconds=OTP_RESEND_SECONDS),
        )
    )
    if recent:
        raise AppError(429, "otp_throttled", "Please wait before requesting another code")
    db.execute(
        update(OtpChallenge)
        .where(
            OtpChallenge.patient_id == p.id,
            OtpChallenge.channel == channel,
            OtpChallenge.consumed_at.is_(None),
        )
        .values(consumed_at=_now())
    )
    code = f"{secrets.randbelow(10**6):06d}"
    db.add(
        OtpChallenge(
            patient_id=p.id,
            channel=channel,
            destination=dest,
            code_hash=_code_hash(p.id, channel, code),
            expires_at=_now() + timedelta(minutes=OTP_TTL_MINUTES),
        )
    )
    db.commit()
    get_sender().send(channel, dest, code)
    return code


def confirm_otp(db: Session, user: User, patient_id: uuid.UUID, channel: str, code: str) -> Patient:
    return _confirm_otp(db, get_own(db, user, patient_id), user, channel, code)


def staff_request_otp(db: Session, clinic: Clinic, patient_id: uuid.UUID, channel: str) -> str:
    """Front desk starts verification; the code goes to the patient's own phone/email."""
    patient, _ = get_registered(db, clinic, patient_id)
    return _request_otp(db, patient, channel)


def staff_confirm_otp(
    db: Session, clinic: Clinic, actor: User, patient_id: uuid.UUID, channel: str, code: str
) -> tuple[Patient, ClinicRegistration]:
    patient, reg = get_registered(db, clinic, patient_id)
    return _confirm_otp(db, patient, actor, channel, code), reg


def _confirm_otp(db: Session, p: Patient, user: User, channel: str, code: str) -> Patient:
    ch = db.scalar(
        select(OtpChallenge)
        .where(
            OtpChallenge.patient_id == p.id,
            OtpChallenge.channel == channel,
            OtpChallenge.consumed_at.is_(None),
        )
        .order_by(OtpChallenge.created_at.desc())
    )
    bad = AppError(400, "invalid_code", "The code is invalid or has expired")
    if ch is None or ch.expires_at <= _now() or ch.attempts >= OTP_MAX_ATTEMPTS:
        raise bad
    if ch.destination != _destination(p, channel):
        raise bad  # contact changed after the code was sent
    ch.attempts += 1
    if not hmac.compare_digest(ch.code_hash, _code_hash(p.id, channel, code)):
        db.commit()
        raise bad
    ch.consumed_at = _now()
    if channel == "mobile":
        p.mobile_verified_at = _now()
    else:
        p.email_verified_at = _now()
    audit.record(
        db,
        action="patient.contact_verified",
        resource_type="patient",
        resource_id=p.id,
        actor_user_id=user.id,
        details={"channel": channel},
    )
    db.commit()
    return p
