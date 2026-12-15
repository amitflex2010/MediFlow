import os
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm, Role
from app.core.storage import get_storage, validate_upload
from app.modules.audit import service as audit
from app.modules.doctors.models import (
    Department,
    DoctorClinic,
    DoctorDocument,
    DoctorProfile,
    DoctorSpecialization,
    Specialization,
)
from app.modules.doctors.schemas import (
    ClinicAssignment,
    ClinicAssociationOut,
    ClinicConfig,
    DepartmentCreate,
    DepartmentUpdate,
    DoctorAdminOut,
    DoctorCreate,
    DoctorOut,
    DoctorUpdate,
    DocumentOut,
    SpecializationBrief,
    SpecializationCreate,
    SpecializationLink,
    SpecializationUpdate,
)
from app.modules.identity import service as identity
from app.modules.identity.models import Membership, User
from app.modules.tenants.models import Clinic

DOC_TYPES = {"image/jpeg", "image/png", "application/pdf"}
PHOTO_TYPES = {"image/jpeg", "image/png"}


# ---------------- specialisations ----------------


def list_specializations(db: Session, tenant_id: uuid.UUID | None, q: str | None = None):
    stmt = select(Specialization).where(Specialization.status == "active")
    stmt = stmt.where(
        Specialization.tenant_id.is_(None)
        if tenant_id is None
        else (Specialization.tenant_id.is_(None) | (Specialization.tenant_id == tenant_id))
    )
    if q:
        esc = q.lower().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        stmt = stmt.where(func.lower(Specialization.name).like(f"%{esc}%", escape="\\"))
    return list(db.scalars(stmt.order_by(Specialization.name)))


def _visible_spec(db: Session, tenant_id: uuid.UUID | None, spec_id: uuid.UUID) -> Specialization:
    s = db.get(Specialization, spec_id)
    if s is None or s.status != "active" or (s.tenant_id not in (None, tenant_id)):
        raise not_found("Specialization")
    return s


def create_specialization(
    db: Session, tenant_id: uuid.UUID | None, data: SpecializationCreate, actor: User
) -> Specialization:
    if data.parent_id:
        parent = _visible_spec(db, tenant_id, data.parent_id)
        if parent.parent_id is not None:
            raise AppError(422, "too_deep", "Sub-specialisations cannot have their own children")
    spec = Specialization(tenant_id=tenant_id, parent_id=data.parent_id, name=data.name.strip())
    db.add(spec)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(409, "specialization_exists", "This specialisation already exists") from e
    audit.record(
        db,
        action="specialization.create",
        resource_type="specialization",
        resource_id=spec.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"name": spec.name},
    )
    db.commit()
    return spec


def update_specialization(
    db: Session,
    tenant_id: uuid.UUID | None,
    spec_id: uuid.UUID,
    data: SpecializationUpdate,
    actor: User,
) -> Specialization:
    spec = db.get(Specialization, spec_id)
    # A tenant may only change its own entries; the platform catalogue only via the platform API.
    if spec is None or spec.tenant_id != tenant_id:
        raise not_found("Specialization")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for k, v in changes.items():
        setattr(spec, k, v.strip() if k == "name" else v)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(409, "specialization_exists", "This specialisation already exists") from e
    audit.record(
        db,
        action="specialization.update",
        resource_type="specialization",
        resource_id=spec.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"fields": sorted(changes)},
    )
    db.commit()
    return spec


# ---------------- departments ----------------


def list_departments(db: Session, clinic: Clinic) -> list[Department]:
    return list(
        db.scalars(select(Department).where(Department.clinic_id == clinic.id).order_by(Department.name))
    )


def create_department(db: Session, clinic: Clinic, data: DepartmentCreate, actor: User) -> Department:
    dept = Department(tenant_id=clinic.tenant_id, clinic_id=clinic.id, name=data.name.strip())
    db.add(dept)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(409, "department_exists", "This department already exists") from e
    audit.record(
        db,
        action="department.create",
        resource_type="department",
        resource_id=dept.id,
        actor_user_id=actor.id,
        tenant_id=clinic.tenant_id,
        details={"clinic_id": str(clinic.id), "name": dept.name},
    )
    db.commit()
    return dept


def update_department(
    db: Session, clinic: Clinic, dept_id: uuid.UUID, data: DepartmentUpdate, actor: User
) -> Department:
    dept = db.scalar(select(Department).where(Department.id == dept_id, Department.clinic_id == clinic.id))
    if dept is None:
        raise not_found("Department")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for k, v in changes.items():
        setattr(dept, k, v.strip() if k == "name" else v)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(409, "department_exists", "This department already exists") from e
    audit.record(
        db,
        action="department.update",
        resource_type="department",
        resource_id=dept.id,
        actor_user_id=actor.id,
        tenant_id=clinic.tenant_id,
        details={"fields": sorted(changes)},
    )
    db.commit()
    return dept


# ---------------- doctor lookup and visibility ----------------


def get_doctor(db: Session, tenant_id: uuid.UUID, doctor_id: uuid.UUID) -> DoctorProfile:
    d = db.scalar(
        select(DoctorProfile).where(DoctorProfile.id == doctor_id, DoctorProfile.tenant_id == tenant_id)
    )
    if d is None:
        raise not_found("Doctor")
    return d


def doctor_for_user(db: Session, user: User) -> DoctorProfile:
    d = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == user.id))
    if d is None:
        raise not_found("Doctor profile")
    return d


def _is_admin(p: Principal) -> bool:
    return p.is_tenant_wide(Perm.DOCTOR_MANAGE)


def _scope(p: Principal) -> set[uuid.UUID] | None:
    return p.accessible_clinic_ids(Perm.DOCTOR_READ)


def _clinics_of(db: Session, doctor_id: uuid.UUID) -> list[DoctorClinic]:
    return list(db.scalars(select(DoctorClinic).where(DoctorClinic.doctor_id == doctor_id)))


def can_view(db: Session, p: Principal, doctor: DoctorProfile) -> bool:
    if doctor.tenant_id != p.tenant_id:
        return False
    if doctor.user_id == p.user.id or _is_admin(p):
        return True
    ids = _scope(p)
    if ids is None:
        return True  # tenant-wide reader
    return any(a.clinic_id in ids and a.status == "active" for a in _clinics_of(db, doctor.id))


def require_view(db: Session, p: Principal, doctor_id: uuid.UUID) -> DoctorProfile:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    doctor = get_doctor(db, p.tenant_id, doctor_id)
    if not can_view(db, p, doctor):
        raise not_found("Doctor")  # same answer as a doctor who does not exist
    return doctor


def require_admin_or_self(db: Session, p: Principal, doctor_id: uuid.UUID) -> DoctorProfile:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    doctor = get_doctor(db, p.tenant_id, doctor_id)
    if _is_admin(p) and p.can(Perm.DOCTOR_MANAGE):
        return doctor
    if doctor.user_id == p.user.id and p.can(Perm.DOCTOR_SELF):
        return doctor
    if can_view(db, p, doctor):
        raise forbidden()
    raise not_found("Doctor")


def require_admin(db: Session, p: Principal, doctor_id: uuid.UUID) -> DoctorProfile:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    doctor = get_doctor(db, p.tenant_id, doctor_id)
    if not _is_admin(p):
        raise forbidden() if can_view(db, p, doctor) else not_found("Doctor")
    return doctor


# ---------------- presentation ----------------


def _specs(db: Session, doctor_id: uuid.UUID) -> list[SpecializationBrief]:
    rows = db.execute(
        select(Specialization, DoctorSpecialization.is_primary)
        .join(DoctorSpecialization, DoctorSpecialization.specialization_id == Specialization.id)
        .where(DoctorSpecialization.doctor_id == doctor_id)
        .order_by(DoctorSpecialization.is_primary.desc(), Specialization.name)
    ).all()
    return [SpecializationBrief(id=s.id, name=s.name, is_primary=prim) for s, prim in rows]


def render(db: Session, p: Principal, doctor: DoctorProfile) -> DoctorOut | DoctorAdminOut:
    user = db.get(User, doctor.user_id)
    assert user is not None
    assocs = _clinics_of(db, doctor.id)
    is_admin = _is_admin(p)
    is_self = doctor.user_id == p.user.id
    if not (is_admin or is_self):
        ids = _scope(p)
        if ids is not None:  # hide configuration of clinics outside the viewer's scope
            assocs = [a for a in assocs if a.clinic_id in ids and a.status == "active"]
        else:
            assocs = [a for a in assocs if a.status == "active"]
    base: dict[str, Any] = {
        "id": doctor.id,
        "user_id": doctor.user_id,
        "full_name": user.full_name,
        "qualifications": doctor.qualifications,
        "experience_years": doctor.experience_years,
        "bio": doctor.bio,
        "verified": doctor.verification_status == "verified",
        "has_photo": doctor.photo_document_id is not None,
        "specializations": _specs(db, doctor.id),
        "clinics": [ClinicAssociationOut.model_validate(a) for a in assocs],
    }
    if not (is_admin or is_self):
        return DoctorOut(**base)
    docs = db.scalars(
        select(DoctorDocument)
        .where(DoctorDocument.doctor_id == doctor.id, DoctorDocument.kind != "photo")
        .order_by(DoctorDocument.created_at)
    )
    registration = None
    if doctor.registration_number:
        registration = {
            "council": doctor.registration_council,
            "number": doctor.registration_number,
            "year": doctor.registration_year,
        }
    return DoctorAdminOut(
        **base,
        email=user.email,
        phone=user.phone,
        user_status=user.status,
        registration=registration,
        verification_status=doctor.verification_status,
        verification_notes=doctor.verification_notes,
        verified_at=doctor.verified_at,
        documents=[DocumentOut.model_validate(d) for d in docs],
    )


def list_doctors(
    db: Session,
    p: Principal,
    *,
    specialization_id: uuid.UUID | None,
    clinic_id: uuid.UUID | None,
    q: str | None,
    verified: bool | None,
) -> list[DoctorProfile]:
    assert p.tenant_id is not None
    stmt = (
        select(DoctorProfile)
        .join(User, User.id == DoctorProfile.user_id)
        .where(DoctorProfile.tenant_id == p.tenant_id)
    )
    if not _is_admin(p):
        ids = _scope(p)
        if ids is not None:
            visible = select(DoctorClinic.doctor_id).where(
                DoctorClinic.clinic_id.in_(ids), DoctorClinic.status == "active"
            )
            stmt = stmt.where(DoctorProfile.id.in_(visible) | (DoctorProfile.user_id == p.user.id))
    if clinic_id:
        stmt = stmt.where(
            DoctorProfile.id.in_(
                select(DoctorClinic.doctor_id).where(
                    DoctorClinic.clinic_id == clinic_id, DoctorClinic.status == "active"
                )
            )
        )
    if specialization_id:
        stmt = stmt.where(
            DoctorProfile.id.in_(
                select(DoctorSpecialization.doctor_id).where(
                    DoctorSpecialization.specialization_id == specialization_id
                )
            )
        )
    if verified is not None:
        stmt = stmt.where((DoctorProfile.verification_status == "verified") == verified)
    if q:
        esc = q.lower().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        stmt = stmt.where(func.lower(User.full_name).like(f"%{esc}%", escape="\\"))
    return list(db.scalars(stmt.order_by(User.full_name).limit(200)))


# ---------------- create / update ----------------


def _check_clinics(
    db: Session, tenant_id: uuid.UUID, assignments: list[ClinicAssignment]
) -> dict[uuid.UUID, Clinic]:
    ids = [a.clinic_id for a in assignments]
    if len(set(ids)) != len(ids):
        raise AppError(422, "duplicate_clinic", "Each clinic can only be listed once")
    clinics = {
        c.id: c for c in db.scalars(select(Clinic).where(Clinic.tenant_id == tenant_id, Clinic.id.in_(ids)))
    }
    if set(clinics) != set(ids):
        raise not_found("Clinic")
    for a in assignments:
        _check_department(db, a.clinic_id, a.department_id)
    return clinics


def _check_department(db: Session, clinic_id: uuid.UUID, dept_id: uuid.UUID | None) -> None:
    if dept_id is None:
        return
    ok = db.scalar(
        select(Department.id).where(
            Department.id == dept_id, Department.clinic_id == clinic_id, Department.status == "active"
        )
    )
    if ok is None:
        raise not_found("Department")


def _apply_registration(doctor: DoctorProfile, reg) -> None:
    doctor.registration_council = reg.council.strip()
    doctor.registration_number = reg.number.strip()
    doctor.registration_year = reg.year


def sync_clinic_memberships(db: Session, doctor: DoctorProfile) -> None:
    """The doctor's clinic access equals their active associations. Nothing else grants it."""
    active = {a.clinic_id for a in _clinics_of(db, doctor.id) if a.status == "active"}
    db.execute(delete(Membership).where(Membership.user_id == doctor.user_id, Membership.role == Role.DOCTOR))
    for cid in active:
        db.add(Membership(user_id=doctor.user_id, clinic_id=cid, role=Role.DOCTOR))


def _set_specializations(
    db: Session, tenant_id: uuid.UUID, doctor: DoctorProfile, links: list[SpecializationLink]
) -> None:
    ids = [link.specialization_id for link in links]
    if len(set(ids)) != len(ids):
        raise AppError(422, "duplicate_specialization", "A specialisation can only be listed once")
    for sid in ids:
        _visible_spec(db, tenant_id, sid)
    primaries = [link for link in links if link.is_primary]
    if len(primaries) > 1:
        raise AppError(422, "one_primary", "Only one specialisation can be primary")
    db.execute(delete(DoctorSpecialization).where(DoctorSpecialization.doctor_id == doctor.id))
    for i, link in enumerate(links):
        db.add(
            DoctorSpecialization(
                doctor_id=doctor.id,
                specialization_id=link.specialization_id,
                is_primary=link.is_primary or (not primaries and i == 0),
            )
        )


def _assoc_from(tenant_id: uuid.UUID, doctor_id: uuid.UUID, a: ClinicAssignment) -> DoctorClinic:
    return DoctorClinic(
        tenant_id=tenant_id,
        doctor_id=doctor_id,
        clinic_id=a.clinic_id,
        **a.model_dump(exclude={"clinic_id"}, mode="json"),
    )


def create_doctor(
    db: Session, tenant_id: uuid.UUID, data: DoctorCreate, actor: User
) -> tuple[DoctorProfile, str]:
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise AppError(409, "email_in_use", "A user with this email already exists")
    _check_clinics(db, tenant_id, data.clinics)
    user = User(
        tenant_id=tenant_id,
        email=email,
        full_name=data.full_name,
        phone=data.phone,
        designation="Doctor",
        status="pending",
    )
    db.add(user)
    db.flush()
    doctor = DoctorProfile(
        user_id=user.id,
        tenant_id=tenant_id,
        qualifications=[q.model_dump(mode="json") for q in data.qualifications],
        experience_years=data.experience_years,
        bio=data.bio,
    )
    if data.registration:
        _apply_registration(doctor, data.registration)
    db.add(doctor)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(
            409, "registration_in_use", "This registration number is already used by another doctor"
        ) from e
    for a in data.clinics:
        db.add(_assoc_from(tenant_id, doctor.id, a))
    db.flush()
    _set_specializations(db, tenant_id, doctor, data.specializations)
    sync_clinic_memberships(db, doctor)
    token = identity.create_one_time_token(db, user, "activation")
    audit.record(
        db,
        action="doctor.create",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"user_id": str(user.id), "clinic_ids": [str(a.clinic_id) for a in data.clinics]},
    )
    db.commit()
    return doctor, token


def attach_default_profile(
    db: Session, tenant_id: uuid.UUID, user: User, clinic_ids: list[uuid.UUID], actor: User
) -> DoctorProfile:
    """Used when a user is created with the doctor role through the generic user API."""
    doctor = DoctorProfile(user_id=user.id, tenant_id=tenant_id)
    db.add(doctor)
    db.flush()
    for cid in clinic_ids:
        db.add(DoctorClinic(tenant_id=tenant_id, doctor_id=doctor.id, clinic_id=cid))
    db.flush()
    sync_clinic_memberships(db, doctor)
    audit.record(
        db,
        action="doctor.create",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"via": "user_api"},
    )
    return doctor


def update_doctor(db: Session, p: Principal, doctor: DoctorProfile, data: DoctorUpdate) -> DoctorProfile:
    user = db.get(User, doctor.user_id)
    assert user is not None
    changes = data.model_dump(exclude_unset=True, mode="json")
    if "full_name" in changes and data.full_name:
        user.full_name = data.full_name
    if "phone" in changes:
        user.phone = data.phone
    for k in ("qualifications", "experience_years", "bio"):
        if k in changes:
            setattr(doctor, k, changes[k])
    if data.registration is not None:
        changed = (doctor.registration_council, doctor.registration_number, doctor.registration_year) != (
            data.registration.council.strip(),
            data.registration.number.strip(),
            data.registration.year,
        )
        _apply_registration(doctor, data.registration)
        if changed and doctor.verification_status in ("verified", "pending"):
            # Credentials changed: the earlier verification no longer applies.
            doctor.verification_status = "unverified"
            doctor.verified_by = doctor.verified_at = None
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(
            409, "registration_in_use", "This registration number is already used by another doctor"
        ) from e
    audit.record(
        db,
        action="doctor.update",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=p.user.id,
        tenant_id=doctor.tenant_id,
        details={"fields": sorted(changes)},
    )
    db.commit()
    return doctor


def set_specializations(
    db: Session, p: Principal, doctor: DoctorProfile, links: list[SpecializationLink]
) -> None:
    _set_specializations(db, doctor.tenant_id, doctor, links)
    audit.record(
        db,
        action="doctor.specializations_change",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=p.user.id,
        tenant_id=doctor.tenant_id,
        details={"specialization_ids": [str(link.specialization_id) for link in links]},
    )
    db.commit()


def upsert_clinic(
    db: Session, p: Principal, doctor: DoctorProfile, clinic_id: uuid.UUID, cfg: ClinicConfig
) -> None:
    clinic = db.scalar(select(Clinic).where(Clinic.id == clinic_id, Clinic.tenant_id == doctor.tenant_id))
    if clinic is None:
        raise not_found("Clinic")
    _check_department(db, clinic_id, cfg.department_id)
    assoc = db.scalar(
        select(DoctorClinic).where(DoctorClinic.doctor_id == doctor.id, DoctorClinic.clinic_id == clinic_id)
    )
    values = cfg.model_dump(mode="json")
    old_status = assoc.status if assoc else None
    if assoc is None:
        db.add(
            _assoc_from(
                doctor.tenant_id, doctor.id, ClinicAssignment(clinic_id=clinic_id, **cfg.model_dump())
            )
        )
    else:
        for k, v in values.items():
            setattr(assoc, k, v)
    db.flush()
    sync_clinic_memberships(db, doctor)
    audit.record(
        db,
        action="doctor.clinic_change",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=p.user.id,
        tenant_id=doctor.tenant_id,
        details={
            "clinic_id": str(clinic_id),
            "from_status": old_status,
            "to_status": cfg.status,
            "consultation_fee": str(cfg.consultation_fee),
        },
    )
    db.commit()


def set_verification(
    db: Session, p: Principal, doctor: DoctorProfile, status: str, notes: str | None
) -> None:
    if status == "verified" and not doctor.registration_number:
        raise AppError(
            422, "registration_missing", "Registration details are required before a doctor can be verified"
        )
    old = doctor.verification_status
    doctor.verification_status = status
    doctor.verification_notes = notes
    doctor.verified_by = p.user.id if status == "verified" else None
    doctor.verified_at = datetime.now(UTC) if status == "verified" else None
    audit.record(
        db,
        action="doctor.verification",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=p.user.id,
        tenant_id=doctor.tenant_id,
        details={"from": old, "to": status},
    )
    db.commit()


def submit_for_verification(db: Session, p: Principal, doctor: DoctorProfile) -> None:
    if not doctor.registration_number:
        raise AppError(422, "registration_missing", "Add your registration details first")
    if doctor.verification_status == "verified":
        return
    doctor.verification_status = "pending"
    audit.record(
        db,
        action="doctor.verification_submitted",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=p.user.id,
        tenant_id=doctor.tenant_id,
    )
    db.commit()


# ---------------- documents and photo ----------------


def _clean_filename(name: str | None) -> str:
    base = os.path.basename((name or "file").replace("\\", "/")).strip() or "file"
    return "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*')[:200] or "file"


def add_document(
    db: Session,
    p: Principal,
    doctor: DoctorProfile,
    kind: str,
    filename: str | None,
    declared: str | None,
    data: bytes,
) -> DoctorDocument:
    allowed = PHOTO_TYPES if kind == "photo" else DOC_TYPES
    ctype = validate_upload(data, declared, allowed)
    storage = get_storage()
    key = storage.put(data)
    doc = DoctorDocument(
        tenant_id=doctor.tenant_id,
        doctor_id=doctor.id,
        kind=kind,
        filename=_clean_filename(filename),
        content_type=ctype,
        size_bytes=len(data),
        storage_key=key,
        uploaded_by=p.user.id,
    )
    try:
        db.add(doc)
        db.flush()
        if kind == "photo":
            old = doctor.photo_document_id
            doctor.photo_document_id = doc.id
            if old:
                prev = db.get(DoctorDocument, old)
                if prev:
                    storage.delete(prev.storage_key)
                    db.delete(prev)
        audit.record(
            db,
            action="doctor.document_upload",
            resource_type="doctor",
            resource_id=doctor.id,
            actor_user_id=p.user.id,
            tenant_id=doctor.tenant_id,
            details={"kind": kind, "document_id": str(doc.id), "size": len(data)},
        )
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    return doc


def get_document(db: Session, doctor: DoctorProfile, doc_id: uuid.UUID) -> DoctorDocument:
    doc = db.scalar(
        select(DoctorDocument).where(
            DoctorDocument.id == doc_id, DoctorDocument.doctor_id == doctor.id, DoctorDocument.kind != "photo"
        )
    )
    if doc is None:
        raise not_found("Document")
    return doc


def delete_document(db: Session, p: Principal, doctor: DoctorProfile, doc_id: uuid.UUID) -> None:
    doc = get_document(db, doctor, doc_id)
    key = doc.storage_key
    db.delete(doc)
    audit.record(
        db,
        action="doctor.document_delete",
        resource_type="doctor",
        resource_id=doctor.id,
        actor_user_id=p.user.id,
        tenant_id=doctor.tenant_id,
        details={"document_id": str(doc_id), "kind": doc.kind},
    )
    db.commit()
    get_storage().delete(key)


def read_photo(db: Session, doctor: DoctorProfile) -> tuple[bytes, str]:
    if doctor.photo_document_id is None:
        raise not_found("Photo")
    doc = db.get(DoctorDocument, doctor.photo_document_id)
    if doc is None:
        raise not_found("Photo")
    return get_storage().get(doc.storage_key), doc.content_type
