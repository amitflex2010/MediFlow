import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.main import app
from tests.conftest import make_clinic, make_doctor, make_user, register_patient

API = "/api/v1"


def next_monday(weeks_ahead=2) -> date:
    d = date.today() + timedelta(days=7 * weeks_ahead)
    return d - timedelta(days=d.weekday())


MON = next_monday()


def sched(clinic_id, day=0, start="09:00", end="12:00", **over):
    body = {
        "clinic_id": clinic_id,
        "day_of_week": day,
        "start": start,
        "end": end,
        "slot_duration_minutes": 30,
        "effective_from": str(date.today()),
    }
    body.update(over)
    return body


def world(client, two_tenants, *, approval=False, settings=None, hours=True):
    """Tenant A: clinic, a verified doctor with Monday hours, a receptionist and a patient."""
    a = two_tenants["a"]
    admin, c1 = a["admin"], a["clinic"]["id"]
    doctor, dhead = make_doctor(client, admin, [c1])
    r = client.post(f"{API}/doctors/{doctor['id']}/verification", headers=admin, json={"status": "verified"})
    assert r.status_code == 200, r.text
    if approval:
        cfg = {"consultation_types": ["in_person"], "slot_duration_minutes": 30, "requires_approval": True}
        assert (
            client.put(f"{API}/doctors/{doctor['id']}/clinics/{c1}", headers=admin, json=cfg).status_code
            == 200
        )
    if hours:
        assert (
            client.post(f"{API}/doctors/{doctor['id']}/schedules", headers=admin, json=sched(c1)).status_code
            == 201
        )
    if settings:
        r = client.patch(f"{API}/clinics/{c1}", headers=admin, json={"settings": {"booking": settings}})
        assert r.status_code == 200, r.text
    _, rec = make_user(client, admin, "rec@alpha.test", "receptionist", [c1])
    pat, profile = register_patient(client)
    return {
        "admin": admin,
        "c1": c1,
        "doctor": doctor,
        "dhead": dhead,
        "rec": rec,
        "pat": pat,
        "profile": profile,
    }


def free_slots(client, headers, w, d=MON, discover=True):
    if discover:
        url = f"{API}/discover/doctors/{w['doctor']['id']}/availability"
    else:
        url = f"{API}/doctors/{w['doctor']['id']}/availability"
    r = client.get(url, headers=headers, params={"clinic_id": w["c1"], "from_date": str(d)})
    assert r.status_code == 200, r.text
    return r.json()["slots"]


def body(w, slot, **over):
    b = {
        "patient_id": w["profile"]["id"],
        "doctor_id": w["doctor"]["id"],
        "clinic_id": w["c1"],
        "start_at": slot["start_at"],
        "reason": "Fever for two days",
    }
    b.update(over)
    return b


def book(client, headers, w, slot, expect=201, **over):
    r = client.post(f"{API}/appointments", headers=headers, json=body(w, slot, **over))
    assert r.status_code == expect, r.text
    return r.json()


def status(client, headers, appt_id, target, expect=200, reason=None):
    r = client.post(
        f"{API}/appointments/{appt_id}/status", headers=headers, json={"status": target, "reason": reason}
    )
    assert r.status_code == expect, r.text
    return r.json()


def move_to_today(db, appt_id, minutes_from_now):
    """Test helper: shifts an appointment and its slot to `minutes_from_now`, to exercise day-of rules."""
    start = datetime.now(UTC) + timedelta(minutes=minutes_from_now)
    end = start + timedelta(minutes=30)
    for table, col in (("appointments", "id"), ("slot_reservations", "appointment_id")):
        db.execute(
            text(f"UPDATE {table} SET start_at = :s, end_at = :e WHERE {col} = :i"),
            {"s": start, "e": end, "i": appt_id},
        )
    db.commit()


# ---------------- discovery and patient booking ----------------


def test_discovery_only_lists_verified_doctors_and_filters(client, two_tenants):
    a = two_tenants["a"]
    admin, c1 = a["admin"], a["clinic"]["id"]
    doctor, _ = make_doctor(client, admin, [c1])
    pat, _ = register_patient(client)
    assert client.get(f"{API}/discover/doctors", headers=pat).json() == []  # not verified yet
    client.post(f"{API}/doctors/{doctor['id']}/verification", headers=admin, json={"status": "verified"})
    found = client.get(f"{API}/discover/doctors", headers=pat).json()
    assert [d["id"] for d in found] == [doctor["id"]]
    assert found[0]["clinics"][0]["consultation_fee"] == "500.00"
    assert client.get(f"{API}/discover/doctors", headers=pat, params={"q": "rao"}).json() != []
    assert client.get(f"{API}/discover/doctors", headers=pat, params={"q": "nobody"}).json() == []
    assert client.get(f"{API}/discover/doctors", headers=pat, params={"clinic_id": c1}).json() != []
    # staff are not patients: the discovery endpoints are for the patient portal
    assert client.get(f"{API}/discover/doctors", headers=admin).status_code == 403


def test_patient_books_self_and_gets_reference(client, two_tenants):
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    appt = book(client, w["pat"], w, slot)
    assert re.fullmatch(r"MF-[A-Z0-9]{4}-[A-Z0-9]{4}", appt["reference"])
    assert appt["status"] == "confirmed" and appt["source"] == "patient_portal"
    assert [h["event"] for h in appt["history"]] == ["created"]
    assert set(appt["actions"]) == {"cancelled", "reschedule"}
    # registered at the clinic as part of booking, so staff can find the patient
    found = client.get(f"{API}/clinics/{w['c1']}/patients", headers=w["rec"], params={"q": "Asha"})
    assert found.status_code == 200 and found.json() != []
    # the slot is gone for everyone
    assert slot["start_at"] not in [s["start_at"] for s in free_slots(client, w["pat"], w)]
    _, other = register_patient(
        client, first_name="Ravi", email="ravi@pat.test", mobile="9876500002", date_of_birth="1985-02-02"
    )
    book(client, w["pat"], w, slot, 409, patient_id=w["profile"]["id"])  # same slot again


def test_patient_cannot_book_unverified_doctor_or_others_profile(client, two_tenants):
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    other_pat, other_profile = register_patient(
        client, first_name="Ravi", email="ravi@pat.test", mobile="9876500002", date_of_birth="1985-02-02"
    )
    book(client, w["pat"], w, slot, 404, patient_id=other_profile["id"])  # not their profile
    book(client, other_pat, w, slot, 404, patient_id=w["profile"]["id"])
    client.post(
        f"{API}/doctors/{w['doctor']['id']}/verification",
        headers=w["admin"],
        json={"status": "rejected", "notes": "x"},
    )
    book(client, w["pat"], w, slot, 404)
    assert (
        client.get(
            f"{API}/discover/doctors/{w['doctor']['id']}/availability",
            headers=w["pat"],
            params={"clinic_id": w["c1"], "from_date": str(MON)},
        ).status_code
        == 404
    )


def test_patient_books_for_family_member(client, two_tenants):
    w = world(client, two_tenants)
    r = client.post(
        f"{API}/me/patients",
        headers=w["pat"],
        json={
            "first_name": "Mia",
            "last_name": "Verma",
            "date_of_birth": "2018-03-01",
            "gender": "female",
            "relationship": "child",
        },
    )
    assert r.status_code == 201, r.text
    child = r.json()
    slot = free_slots(client, w["pat"], w)[0]
    appt = book(client, w["pat"], w, slot, patient_id=child["id"])
    assert appt["patient_name"].startswith("Mia")


def test_patient_cannot_hold_two_overlapping_appointments(client, two_tenants):
    w = world(client, two_tenants)
    admin, c1 = w["admin"], w["c1"]
    doc2, _ = make_doctor(
        client,
        admin,
        [c1],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9", "year": 2010},
    )
    client.post(f"{API}/doctors/{doc2['id']}/verification", headers=admin, json={"status": "verified"})
    client.post(f"{API}/doctors/{doc2['id']}/schedules", headers=admin, json=sched(c1))
    slot = free_slots(client, w["pat"], w)[0]
    book(client, w["pat"], w, slot)
    r = client.post(f"{API}/appointments", headers=w["pat"], json=body(w, slot, doctor_id=doc2["id"]))
    assert r.status_code == 409 and r.json()["error"]["code"] == "patient_double_booked"
    # the failed attempt left no stray hold on the second doctor
    assert slot["start_at"] in [
        s["start_at"]
        for s in client.get(
            f"{API}/doctors/{doc2['id']}/availability",
            headers=admin,
            params={"clinic_id": c1, "from_date": str(MON)},
        ).json()["slots"]
    ]


# ---------------- booking rules ----------------


def test_booking_window_and_notice_follow_clinic_policy(client, two_tenants):
    w = world(client, two_tenants, settings={"min_notice_minutes": 14 * 24 * 60})
    assert (
        client.get(f"{API}/clinics/{w['c1']}/booking-policy", headers=w["pat"]).json()["min_notice_minutes"]
        == 20160
    )
    soon = next_monday(1)
    # discovery already hides slots the patient could not book
    assert free_slots(client, w["pat"], w, soon) == []
    # a receptionist is not bound by the patient notice rule, but is by the window
    client.post(
        f"{API}/clinics/{w['c1']}/patients/register-existing",
        headers=w["rec"],
        json={"patient_id": w["profile"]["id"]},
    )
    slot = free_slots(client, w["rec"], w, soon, discover=False)[0]
    book(client, w["rec"], w, slot)
    far = date.today() + timedelta(days=70)
    far -= timedelta(days=far.weekday())
    far_slot = free_slots(client, w["rec"], w, far, discover=False)[0]
    r = client.post(
        f"{API}/appointments", headers=w["rec"], json=body(w, far_slot, patient_id=w["profile"]["id"])
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "outside_booking_window"


def test_staff_must_book_registered_patients_at_their_clinic(client, two_tenants):
    w = world(client, two_tenants)
    slot = free_slots(client, w["rec"], w, discover=False)[0]
    r = client.post(f"{API}/appointments", headers=w["rec"], json=body(w, slot))
    assert r.status_code == 422 and r.json()["error"]["code"] == "patient_not_registered"
    r = client.post(
        f"{API}/clinics/{w['c1']}/patients/register-existing",
        headers=w["rec"],
        json={"patient_id": w["profile"]["id"]},
    )
    assert r.status_code in (200, 201), r.text
    appt = book(client, w["rec"], w, slot, source="phone")
    assert appt["source"] == "phone" and appt["status"] == "confirmed"


def test_approval_workflow_confirm_and_reject(client, two_tenants):
    w = world(client, two_tenants, approval=True)
    s = free_slots(client, w["pat"], w)
    first = book(client, w["pat"], w, s[0])
    assert first["status"] == "requested"
    assert status(client, w["rec"], first["id"], "confirmed")["status"] == "confirmed"
    second = book(client, w["pat"], w, s[1], patient_id=w["profile"]["id"])
    assert second["status"] == "requested"
    status(client, w["rec"], second["id"], "cancelled", 422)  # rejecting needs a reason
    rejected = status(client, w["rec"], second["id"], "cancelled", reason="Doctor unavailable")
    assert rejected["status"] == "cancelled"
    assert s[1]["start_at"] in [x["start_at"] for x in free_slots(client, w["pat"], w)]  # slot released


# ---------------- cancel and reschedule ----------------


def test_cancel_and_reschedule_by_patient(client, two_tenants):
    w = world(client, two_tenants, settings={"cancel_cutoff_minutes": 0})
    s = free_slots(client, w["pat"], w)
    appt = book(client, w["pat"], w, s[0])
    moved = client.post(
        f"{API}/appointments/{appt['id']}/reschedule", headers=w["pat"], json={"start_at": s[1]["start_at"]}
    )
    assert moved.status_code == 200, moved.text
    m = moved.json()
    assert (
        m["reference"] == appt["reference"]
        and m["reschedule_count"] == 1
        and m["start_at"] == s[1]["start_at"]
    )
    assert [h["event"] for h in m["history"]] == ["created", "rescheduled"]
    free = [x["start_at"] for x in free_slots(client, w["pat"], w)]
    assert s[0]["start_at"] in free and s[1]["start_at"] not in free
    r = client.post(
        f"{API}/appointments/{appt['id']}/cancel", headers=w["pat"], json={"reason": "Feeling better"}
    )
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and r.json()["actions"] == []
    assert s[1]["start_at"] in [x["start_at"] for x in free_slots(client, w["pat"], w)]
    # cancelled is final
    assert (
        client.post(
            f"{API}/appointments/{appt['id']}/cancel", headers=w["pat"], json={"reason": "again please"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{API}/appointments/{appt['id']}/reschedule",
            headers=w["pat"],
            json={"start_at": s[2]["start_at"]},
        ).status_code
        == 409
    )


def test_many_patients_grabbing_one_slot_at_once_get_exactly_one_booking(client, two_tenants, db):
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    people = [
        register_patient(client, first_name=f"P{i}", email=f"p{i}@pat.test", mobile=f"987650010{i}")
        for i in range(8)
    ]
    start = Barrier(len(people))

    def grab(person):
        headers, profile = person
        own = TestClient(app)
        start.wait()
        return own.post(f"{API}/appointments", headers=headers, json=body(w, slot, patient_id=profile["id"]))

    with ThreadPoolExecutor(len(people)) as pool:
        codes = sorted(r.status_code for r in pool.map(grab, people))
    assert codes == [201] + [409] * 7
    assert db.scalar(text("select count(*) from appointments")) == 1


def test_reschedule_to_overlapping_or_taken_slot(client, two_tenants):
    w = world(client, two_tenants, settings={"cancel_cutoff_minutes": 0})
    s = free_slots(client, w["pat"], w)
    other_pat, other = register_patient(
        client, first_name="Ravi", email="ravi@pat.test", mobile="9876500002", date_of_birth="1985-02-02"
    )
    mine = book(client, w["pat"], w, s[0])
    theirs = book(client, other_pat, w, s[1], patient_id=other["id"])
    r = client.post(
        f"{API}/appointments/{mine['id']}/reschedule", headers=w["pat"], json={"start_at": s[1]["start_at"]}
    )
    assert r.status_code == 409
    # the failed move changed nothing: still booked at the original time
    again = client.get(f"{API}/appointments/{mine['id']}", headers=w["pat"]).json()
    assert again["start_at"] == s[0]["start_at"] and again["reschedule_count"] == 0
    assert s[0]["start_at"] not in [x["start_at"] for x in free_slots(client, w["pat"], w)]
    assert theirs["status"] == "confirmed"


def test_patient_changes_blocked_inside_cutoff_but_staff_may(client, two_tenants):
    w = world(client, two_tenants, settings={"cancel_cutoff_minutes": 14 * 24 * 60})
    s = free_slots(client, w["pat"], w)
    appt = book(client, w["pat"], w, s[0])
    r = client.post(
        f"{API}/appointments/{appt['id']}/cancel", headers=w["pat"], json={"reason": "Cannot come"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "change_window_closed"
    assert (
        client.post(
            f"{API}/appointments/{appt['id']}/reschedule",
            headers=w["pat"],
            json={"start_at": s[1]["start_at"]},
        ).status_code
        == 409
    )
    assert client.get(f"{API}/appointments/{appt['id']}", headers=w["pat"]).json()["actions"] == []
    assert (
        client.post(
            f"{API}/appointments/{appt['id']}/reschedule",
            headers=w["rec"],
            json={"start_at": s[1]["start_at"]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{API}/appointments/{appt['id']}/cancel", headers=w["rec"], json={"reason": "Patient called"}
        ).status_code
        == 200
    )


def test_rescheduling_an_approval_appointment_asks_again(client, two_tenants):
    w = world(client, two_tenants, approval=True, settings={"cancel_cutoff_minutes": 0})
    s = free_slots(client, w["pat"], w)
    appt = book(client, w["pat"], w, s[0])
    status(client, w["rec"], appt["id"], "confirmed")
    r = client.post(
        f"{API}/appointments/{appt['id']}/reschedule", headers=w["pat"], json={"start_at": s[2]["start_at"]}
    )
    assert r.json()["status"] == "requested"


# ---------------- lifecycle ----------------


def test_full_lifecycle_with_validation_and_history(client, two_tenants, db):
    w = world(client, two_tenants)
    appt = book(client, w["pat"], w, free_slots(client, w["pat"], w)[0])
    aid = appt["id"]
    status(client, w["rec"], aid, "completed", 409)  # cannot skip ahead
    status(client, w["rec"], aid, "checked_in", 409)  # not the day of the appointment
    status(client, w["rec"], aid, "no_show", 409)  # not started yet
    move_to_today(db, aid, 30)
    assert (
        client.get(f"{API}/appointments/{aid}", headers=w["rec"]).json()["actions"].count("checked_in") == 1
    )
    status(client, w["dhead"], aid, "checked_in", 403)  # doctors do not run the front desk
    status(client, w["pat"], aid, "checked_in", 403)
    status(client, w["rec"], aid, "checked_in")
    status(client, w["rec"], aid, "waiting")
    status(client, w["rec"], aid, "checked_in", 409)  # no repeating a step
    status(client, w["dhead"], aid, "cancelled", 403, reason="not mine to cancel")
    assert status(client, w["dhead"], aid, "in_consultation")["actions"] == ["completed"]
    done = status(client, w["dhead"], aid, "completed")
    assert done["status"] == "completed" and done["actions"] == []
    status(client, w["rec"], aid, "cancelled", 409, reason="too late now")
    assert [h["to_status"] for h in done["history"]] == [
        "confirmed",
        "checked_in",
        "waiting",
        "in_consultation",
        "completed",
    ]
    assert all(h["actor_user_id"] for h in done["history"])


def test_no_show_after_start_frees_nothing_but_is_final(client, two_tenants, db):
    w = world(client, two_tenants)
    appt = book(client, w["pat"], w, free_slots(client, w["pat"], w)[0])
    move_to_today(db, appt["id"], -45)
    assert status(client, w["rec"], appt["id"], "no_show")["status"] == "no_show"
    status(client, w["rec"], appt["id"], "checked_in", 409)


def test_history_is_append_only(client, two_tenants, db):
    w = world(client, two_tenants)
    book(client, w["pat"], w, free_slots(client, w["pat"], w)[0])
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE appointment_status_history SET reason = 'edited'"))
        db.commit()
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM appointment_status_history"))
        db.commit()
    db.rollback()


def test_walk_in_is_checked_in_on_the_current_slot(client, two_tenants):
    w = world(client, two_tenants, hours=False)
    ist = ZoneInfo("Asia/Kolkata")
    now_local = datetime.now(ist)
    if now_local.hour == 23 and now_local.minute >= 30:
        pytest.skip("no slot left today")
    day = now_local.weekday()
    mine = sched(w["c1"], day=day, start="00:00", end="23:30", effective_from=str(now_local.date()))
    assert (
        client.post(f"{API}/doctors/{w['doctor']['id']}/schedules", headers=w["admin"], json=mine).status_code
        == 201
    )
    client.post(
        f"{API}/clinics/{w['c1']}/patients/register-existing",
        headers=w["rec"],
        json={"patient_id": w["profile"]["id"]},
    )
    slot_start = now_local.replace(
        minute=0 if now_local.minute < 30 else 30, second=0, microsecond=0
    ).astimezone(UTC)
    r = client.post(
        f"{API}/appointments",
        headers=w["rec"],
        json=body(w, {"start_at": slot_start.isoformat()}, source="walk_in"),
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "checked_in" and r.json()["walk_in"] is True
    assert r.json()["queue_number"] == 1  # walk-ins join the queue straight away
    # a patient may never book a slot that already started
    r = client.post(
        f"{API}/appointments",
        headers=w["pat"],
        json=body(w, {"start_at": (slot_start + timedelta(minutes=30)).isoformat()}),
    )
    assert r.status_code in (404, 409, 422)


# ---------------- visibility ----------------


def test_visibility_and_listing_filters(client, two_tenants):
    w = world(client, two_tenants)
    s = free_slots(client, w["pat"], w)
    mine = book(client, w["pat"], w, s[0])
    other_pat, other = register_patient(
        client, first_name="Ravi", email="ravi@pat.test", mobile="9876500002", date_of_birth="1985-02-02"
    )
    theirs = book(client, other_pat, w, s[1], patient_id=other["id"])
    # patients see only their own
    assert [a["id"] for a in client.get(f"{API}/appointments", headers=w["pat"]).json()] == [mine["id"]]
    assert client.get(f"{API}/appointments/{theirs['id']}", headers=w["pat"]).status_code == 404
    assert (
        client.post(
            f"{API}/appointments/{theirs['id']}/cancel", headers=w["pat"], json={"reason": "not mine"}
        ).status_code
        == 404
    )
    # staff, the doctor and nobody from another tenant
    assert len(client.get(f"{API}/appointments", headers=w["rec"]).json()) == 2
    assert len(client.get(f"{API}/appointments", headers=w["dhead"]).json()) == 2
    b_admin = two_tenants["b"]["admin"]
    assert client.get(f"{API}/appointments", headers=b_admin).json() == []
    assert client.get(f"{API}/appointments/{mine['id']}", headers=b_admin).status_code == 404
    # a receptionist of another clinic sees nothing here
    a = two_tenants["a"]
    c2 = make_clinic(client, a["admin"], "A2", "Second")["id"]
    _, rec2 = make_user(client, a["admin"], "rec2@alpha.test", "receptionist", [c2])
    assert client.get(f"{API}/appointments", headers=rec2).json() == []
    assert client.get(f"{API}/appointments/{mine['id']}", headers=rec2).status_code == 404
    # another doctor sees only their own appointments
    doc2, d2head = make_doctor(
        client,
        a["admin"],
        [w["c1"]],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9", "year": 2010},
    )
    assert client.get(f"{API}/appointments", headers=d2head).json() == []
    assert client.get(f"{API}/appointments/{mine['id']}", headers=d2head).status_code == 404
    # filters
    f = lambda **p: [x["id"] for x in client.get(f"{API}/appointments", headers=w["rec"], params=p).json()]  # noqa: E731
    assert f(patient_id=w["profile"]["id"]) == [mine["id"]]
    assert f(status="cancelled") == []
    assert sorted(f(status=["confirmed", "requested"])) == sorted([mine["id"], theirs["id"]])
    assert f(from_date=str(MON), to_date=str(MON)) != [] and f(from_date=str(MON + timedelta(days=1))) == []
    assert f(when="past") == [] and len(f(when="upcoming")) == 2
    assert f(consultation_type="teleconsultation") == []
    assert client.get(f"{API}/appointments", headers=w["rec"], params={"status": "bogus"}).status_code == 422
