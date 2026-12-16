"""One clinic day, start to finish, through the API: setup, booking, front desk, doctor, billing.

Each step is what a person at the clinic would do, in order, with their own sign-in. The database is
touched only to move one future appointment to today. Rules and refusals are tested per module; consent
between clinics, concurrency and backups are covered elsewhere (see docs/release/sign-off.md).
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.modules.notifications.delivery import tick
from tests.conftest import (
    make_clinic,
    make_doctor,
    make_tenant,
    make_user,
    register_patient,
)
from tests.test_ai import call, fake  # noqa: F401  (a stand-in model: no network)
from tests.test_appointments import API, move_to_today, sched
from tests.test_billing import key
from tests.test_labs import PDF
from tests.test_notifications import Outbox, due_in

IST = ZoneInfo("Asia/Kolkata")


def test_a_clinic_day_from_setup_to_closing_the_bill(client, platform, db, fake):  # noqa: F811
    now = datetime.now(IST)
    if now.hour >= 22:
        pytest.skip("too close to midnight for a same-day walk-in and booking")

    # --- the organisation and its clinic are set up ---
    _, admin = make_tenant(client, platform, "sunrise")
    clinic = make_clinic(client, admin, "MAIN", "Sunrise Clinic")
    cid = clinic["id"]
    _, desk = make_user(client, admin, "desk@sunrise.test", "receptionist", [cid])
    doctor, doc = make_doctor(client, admin, [cid], email="dr@sunrise.test")
    did = doctor["id"]
    call(client, "post", f"/doctors/{did}/verification", admin, 200, json={"status": "verified"})
    hours = sched(cid, day=now.weekday(), start="00:00", end="23:30")
    call(client, "post", f"/doctors/{did}/schedules", admin, 201, json=hours)
    visit_day = now.date() + timedelta(days=14)  # same weekday as today
    leave_day = now.date() + timedelta(days=21)
    leave = {
        "kind": "leave",
        "start_date": str(leave_day),
        "end_date": str(leave_day),
        "reason": "Conference",
    }
    call(client, "post", f"/doctors/{did}/exceptions", admin, 201, json=leave)
    price = {"clinic_id": cid, "name": "Dressing", "price": "100", "tax_rate": "0"}
    dressing = call(client, "post", "/billing/services", admin, 201, json=price)

    # --- a patient signs up, adds a child and books ---
    pat, me = register_patient(client, email="meera@pat.test", first_name="Meera")
    child = {
        "first_name": "Kabir",
        "last_name": "Verma",
        "date_of_birth": "2019-03-02",
        "gender": "male",
        "relationship": "child",
    }
    call(client, "post", "/me/patients", pat, 201, json=child)
    assert len(call(client, "get", "/me/patients", pat, 200)) == 2

    def slots(day):
        params = {"clinic_id": cid, "from_date": str(day), "to_date": str(day)}
        url = f"/discover/doctors/{did}/availability"
        return call(client, "get", url, pat, 200, params=params)["slots"]

    assert slots(leave_day) == []  # leave closes the day
    booking = {
        "patient_id": me["id"],
        "doctor_id": did,
        "clinic_id": cid,
        "start_at": slots(visit_day)[0]["start_at"],
        "reason": "Headache",
    }
    appt = call(client, "post", "/appointments", pat, 201, json=booking)
    aid = appt["id"]

    # --- the worker sends the confirmation and, the day before, the reminder ---
    due_in(db, 20)
    mail = Outbox()
    tick(db, mail)
    subjects = [m[2] for m in mail.sent]
    assert "Appointment reminder" in subjects and len(subjects) >= 2

    # --- the day: a walk-in arrives, then the booked patient checks in ---
    move_to_today(db, aid, 40)
    walk_in_patient = {
        "first_name": "Arjun",
        "last_name": "Das",
        "date_of_birth": "1975-01-20",
        "gender": "male",
        "mobile": "9876500009",
    }
    walker = call(client, "post", f"/clinics/{cid}/patients", desk, 201, json=walk_in_patient)
    this_slot = now.replace(minute=0 if now.minute < 30 else 30, second=0, microsecond=0).astimezone(UTC)
    walk_in = {
        "patient_id": walker["id"],
        "doctor_id": did,
        "clinic_id": cid,
        "start_at": this_slot.isoformat(),
        "reason": "Cut on hand",
        "source": "walk_in",
    }
    assert call(client, "post", "/appointments", desk, 201, json=walk_in)["status"] == "checked_in"
    checked = call(client, "post", f"/appointments/{aid}/status", desk, 200, json={"status": "checked_in"})
    assert checked["queue_number"] == 2

    # --- the doctor takes the patients in turn ---
    first = call(client, "post", "/queue/call-next", doc, 200, json={"clinic_id": cid})
    assert first["patient_id"] == walker["id"]
    for step in ("in_consultation", "completed"):
        call(client, "post", f"/appointments/{first['id']}/status", doc, 200, json={"status": step})
    assert call(client, "post", "/queue/call-next", doc, 200, json={"clinic_id": cid})["id"] == aid
    call(client, "post", f"/appointments/{aid}/status", doc, 200, json={"status": "in_consultation"})

    visit = f"/appointments/{aid}"
    vitals = {"bp_systolic": 132, "bp_diastolic": 84, "pulse": 76, "weight": 62, "height": 164}
    call(client, "post", f"{visit}/vitals", doc, 201, json=vitals)
    call(client, "post", f"{visit}/clinical-items", doc, 201, json={"kind": "allergy", "name": "Penicillin"})
    draft = call(client, "post", f"{visit}/consultation", doc, 200)

    # AI help is off until the clinic and the patient both allow it, and only proposes
    notes = {"notes": "fever, cough 3 days. rest and fluids"}
    call(client, "post", f"{visit}/ai/note-draft", doc, 409, json=notes)
    call(client, "put", "/ai/clinic-setting", admin, 200, json={"clinic_id": cid, "enabled": True})
    call(client, "put", f"/me/patients/{me['id']}/ai-consents/{cid}", pat, 200, json={"granted": True})
    suggestion = call(client, "post", f"{visit}/ai/note-draft", doc, 201, json=notes)
    assert call(client, "get", f"{visit}/consultation", doc, 200)["plan"] is None
    accepted = {"version": draft["version"], "fields": {"plan": "Rest and fluids"}}
    call(client, "post", f"/ai/outputs/{suggestion['id']}/accept", doc, 200, json=accepted)

    current = call(client, "get", f"{visit}/consultation", doc, 200)
    dx = call(client, "get", "/diagnoses", doc, 200, params={"q": "I10"})[0]
    record = {
        "version": current["version"],
        "chief_complaint": "Headache for three days",
        "diagnoses": [{"diagnosis_id": dx["id"], "is_primary": True}],
    }
    saved = call(client, "put", f"{visit}/consultation", doc, 200, json=record)

    test = call(client, "get", "/lab-tests", doc, 200, params={"q": "Complete blood count"})[0]
    order = call(client, "post", f"{visit}/lab-orders", doc, 201, json={"test_ids": [test["id"]]})
    final = {"version": saved["version"], "complete_appointment": False}
    call(client, "post", f"{visit}/consultation/finalize", doc, 200, json=final)

    rx = call(client, "post", f"{visit}/prescription", doc, 200)
    medicine = call(client, "get", "/medicines", doc, 200, params={"q": "Paracetamol"})[0]
    line = {
        "medicine_id": medicine["id"],
        "dose": "1 tablet",
        "frequency": "twice daily",
        "duration_days": 3,
        "food": "after_food",
    }
    rx = call(
        client,
        "put",
        f"/prescriptions/{rx['id']}",
        doc,
        200,
        json={"version": rx["version"], "items": [line]},
    )
    rx = call(client, "post", f"/prescriptions/{rx['id']}/review", doc, 200)
    call(client, "post", f"/prescriptions/{rx['id']}/issue", doc, 200, json={"version": rx["version"]})
    call(client, "post", f"{visit}/status", doc, 200, json={"status": "completed"})

    # --- the report comes back and the doctor reads it ---
    form = {"title": "Blood count", "report_date": str(now.date()), "source": "external_lab"}
    report = client.post(
        f"{API}{visit}/reports",
        headers=doc,
        data=form,
        files={"file": ("cbc.pdf", PDF, "application/pdf")},
    )
    assert report.status_code == 201, report.text
    rid = report.json()["id"]
    call(client, "post", f"/reports/{rid}/reviews", doc, 201, json={"note": "Within range"})
    assert order  # ordered during the visit, listed for the patient below
    assert call(client, "get", f"/me/patients/{me['id']}/lab-orders", pat, 200)

    # --- the desk bills the visit and takes payment ---
    bill = {
        "clinic_id": cid,
        "appointment_id": aid,
        "consultation": "consultation",
        "items": [{"service_id": dressing["id"], "quantity": 1}],
        "idempotency_key": key(),
    }
    invoice = call(client, "post", "/invoices", desk, 201, json=bill)
    assert float(invoice["total"]) == 600
    money = {"amount": invoice["total"], "method": "cash", "idempotency_key": key()}
    paid = call(client, "post", f"/invoices/{invoice['id']}/payments", desk, 200, json=money)
    assert paid["status"] == "paid"

    # --- the patient finds everything afterwards ---
    for path in ("prescriptions", "reports", "invoices"):
        assert len(call(client, "get", f"/me/patients/{me['id']}/{path}", pat, 200)) == 1, path
    receipt = client.get(f"{API}/me/payments/{paid['payments'][0]['id']}/receipt", headers=pat)
    assert receipt.status_code == 200 and receipt.content.startswith(b"%PDF")
    assert call(client, "get", f"/me/patients/{me['id']}/timeline", pat, 200)["entries"]
    assert call(client, "get", "/me/notifications", pat, 200)

    # --- closing time: the figures and the audit trail agree with the day ---
    desk_view = call(client, "get", "/front-desk/dashboard", desk, 200)
    assert desk_view["totals"]["completed"] == 2
    day = {"clinic_id": cid, "date_from": str(now.date()), "date_to": str(now.date())}
    call(client, "get", "/analytics/appointments", admin, 200, params=day)
    call(client, "get", "/analytics/money", admin, 200, params=day)
    trail = call(client, "get", "/audit-events", admin, 200, params={"limit": 200})
    done = {e["action"] for e in trail}
    expected = {
        "doctor.verification",
        "patient.staff_create",
        "appointment.status",
        "vitals.record",
        "consultation.finalize",
        "prescription.issue",
        "report.upload",
        "invoice.issue",
        "payment.record",
        "ai.note_draft",
    }
    assert expected <= done, expected - done

    # a second organisation sees none of it
    _, stranger = make_tenant(client, platform, "elsewhere")
    call(client, "get", visit, stranger, 404)
    call(client, "get", f"/invoices/{invoice['id']}", stranger, 404)
