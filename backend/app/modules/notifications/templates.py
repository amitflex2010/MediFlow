"""Built-in wording and the placeholders each event allows. None of them carries clinical detail."""

import re
from dataclasses import dataclass

VISIT = ("patient", "clinic", "doctor", "when", "reference")
PLAIN = ("patient", "clinic")


@dataclass(frozen=True)
class Event:
    label: str
    subject: str
    body: str
    fields: tuple[str, ...]
    link: str
    email: bool = True
    clinical: bool = False  # withheld from the account holder once a child is 18


EVENTS: dict[str, Event] = {
    "booking_requested": Event(
        "Booking requested",
        "Booking request received",
        "The request for {patient} to see {doctor} on {when} has reached {clinic}. Reference {reference}. "
        "We will let you know when it is confirmed.",
        VISIT,
        "/my/appointments",
    ),
    "booking_confirmed": Event(
        "Booking confirmed",
        "Appointment confirmed",
        "{patient} is booked with {doctor} at {clinic} on {when}. Reference {reference}.",
        VISIT,
        "/my/appointments",
    ),
    "rescheduled": Event(
        "Appointment rescheduled",
        "Appointment moved",
        "The appointment for {patient} with {doctor} at {clinic} is now on {when}. Reference {reference}.",
        VISIT,
        "/my/appointments",
    ),
    "cancelled": Event(
        "Appointment cancelled",
        "Appointment cancelled",
        "The appointment for {patient} with {doctor} at {clinic} on {when} is cancelled. "
        "Reference {reference}.",
        VISIT,
        "/my/appointments",
    ),
    "reminder": Event(
        "Reminder before the visit",
        "Appointment reminder",
        "Reminder: {patient} sees {doctor} at {clinic} on {when}. Reference {reference}.",
        VISIT,
        "/my/appointments",
    ),
    "checked_in": Event(
        "Checked in",
        "Checked in",
        "{patient} is checked in at {clinic}.",
        VISIT,
        "/my/appointments",
        email=False,
    ),
    "called": Event(
        "Called from the queue",
        "It is your turn",
        "{doctor} is ready for {patient} at {clinic}.",
        VISIT,
        "/my/appointments",
        email=False,
    ),
    "no_show": Event(
        "Missed appointment",
        "Sorry we missed you",
        "{patient} missed the appointment at {clinic} on {when}. You can book another time.",
        VISIT,
        "/book",
    ),
    "prescription_ready": Event(
        "Prescription ready",
        "A prescription is available",
        "A prescription for {patient} from {clinic} is available in MediFlow.",
        PLAIN,
        "/my/prescriptions",
        clinical=True,
    ),
    "report_ready": Event(
        "Report ready",
        "A report is available",
        "A new report for {patient} from {clinic} is available in MediFlow.",
        PLAIN,
        "/my/reports",
        clinical=True,
    ),
    "payment_receipt": Event(
        "Payment receipt",
        "Payment received",
        "{clinic} received {amount} for {patient}. Receipt {number}.",
        ("patient", "clinic", "amount", "number"),
        "/my/bills",
    ),
    "follow_up_due": Event(
        "Follow-up due",
        "Follow-up visit due",
        "A follow-up for {patient} at {clinic} is due on {when}. Book a time that suits you.",
        ("patient", "clinic", "when"),
        "/book",
        clinical=True,
    ),
}

_FIELD = re.compile(r"\{([^{}]*)\}")


def unknown_fields(text: str, allowed: tuple[str, ...]) -> list[str]:
    return sorted({f for f in _FIELD.findall(text) if f not in allowed})


def render(text: str, values: dict[str, str]) -> str:
    return _FIELD.sub(lambda m: values.get(m.group(1), m.group(0)), text)
