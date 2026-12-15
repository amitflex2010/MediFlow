"""Duplicate-detection rules (kept in one place so they can be tuned or made configurable).

strong    : same mobile AND same date of birth AND same first name (case-insensitive)
ambiguous : same mobile AND same date of birth (e.g. twins sharing a phone), OR
            same first+last name AND same date of birth
Strong matches are always blocked. Ambiguous matches need an explicit "confirm_distinct".
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.modules.patients.models import Patient


@dataclass
class Candidate:
    patient: Patient
    strong: bool


def _norm(s: str | None) -> str:
    return (s or "").strip().lower()


def find_candidates(
    db: Session, *, first_name: str, last_name: str | None, dob: date, mobile: str | None
) -> list[Candidate]:
    same_name = and_(
        func.lower(Patient.first_name) == _norm(first_name),
        func.lower(func.coalesce(Patient.last_name, "")) == _norm(last_name),
    )
    conds = [same_name]
    if mobile:
        conds.append(Patient.mobile == mobile)
    rows = db.scalars(select(Patient).where(Patient.date_of_birth == dob, or_(*conds)).limit(20))
    out: list[Candidate] = []
    for p in rows:
        strong = bool(mobile) and p.mobile == mobile and _norm(p.first_name) == _norm(first_name)
        out.append(Candidate(p, strong))
    return out


def mask_name(first: str, last: str | None) -> str:
    def m(w: str) -> str:
        return w[0] + "*" * max(len(w) - 1, 1)

    return " ".join(m(w) for w in (first, last) if w)


def mask_mobile(mobile: str | None) -> str | None:
    return f"{'•' * 6}{mobile[-4:]}" if mobile else None


def owned_by_other(c: Candidate, owner: uuid.UUID | None) -> bool:
    return c.patient.owner_user_id != owner
