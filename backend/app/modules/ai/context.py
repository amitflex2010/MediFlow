"""What leaves the machine: only what the task needs, with the patient's identifiers taken out of text."""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.modules.patients.models import Patient
from app.modules.patients.service import age_on
from app.modules.records import service as records

MAX_ENTRIES = 150


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_LONG_NUMBER = re.compile(r"(?<!\w)\+?\d(?:[ -]?\d){9,}(?!\w)")  # phone and id numbers


def redact(text: str, patient: Patient) -> str:
    """Best effort: e-mail addresses, long numbers and the patient's own name.

    It cannot catch every way of naming a person (a nickname, a relative, an address).
    """
    text = _LONG_NUMBER.sub("[number]", _EMAIL.sub("[email]", text))
    names = [n.strip() for n in (patient.first_name, patient.last_name) if n and len(n.strip()) > 1]
    for word in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "[patient]", text, flags=re.IGNORECASE)
    return text


def about(patient: Patient) -> str:
    age = f"{age_on(patient.date_of_birth)} years" if patient.date_of_birth else "not recorded"
    return f"Patient age: {age}. Sex: {patient.gender or 'not recorded'}."


@dataclass
class Record:
    ref: str
    date: str
    kind: str
    title: str


def visible_ids(db: Session, patient: Patient, clinic_id: uuid.UUID) -> list[str]:
    entries = records.visible_entries(db, patient.id, clinic_id)
    return [str(e.id) for e in entries]


def history(db: Session, patient: Patient, clinic_id: uuid.UUID) -> tuple[str, list[Record], int]:
    """The entries a doctor here may see, as numbered lines, and how many older ones were left out."""
    entries = records.visible_entries(db, patient.id, clinic_id)
    used = entries[:MAX_ENTRIES]
    index: list[Record] = []
    lines: list[str] = []
    for n, e in enumerate(used, start=1):
        title = "Visit" if e.kind == "visit" else e.title  # the visit title names the doctor
        record = Record(f"R{n}", e.occurred_at.date().isoformat(), e.kind, redact(title, patient))
        index.append(record)
        parts = [record.ref, record.date, e.kind, record.title]
        if e.summary:
            parts.append(redact(e.summary, patient))
        if not e.current:
            parts.append("(no longer current)")
        lines.append(" | ".join(parts))
    return "\n".join(lines), index, len(entries) - len(used)
