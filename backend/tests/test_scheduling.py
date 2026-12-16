from datetime import date, timedelta
from zoneinfo import ZoneInfo

from tests.conftest import make_clinic, make_doctor, make_user, register_patient

API = "/api/v1"


def next_monday(weeks_ahead=2) -> date:
    d = date.today() + timedelta(days=7 * weeks_ahead)
    return d - timedelta(days=d.weekday())


MON = next_monday()


def sched(clinic_id, start="09:00", end="12:00", day=0, **over):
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


def add(client, admin, doctor, body, expect=201):
    r = client.post(f"{API}/doctors/{doctor['id']}/schedules", headers=admin, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def slots(client, headers, doctor, clinic, d=MON, to=None, ctype="in_person"):
    r = client.get(
        f"{API}/doctors/{doctor['id']}/availability",
        headers=headers,
        params={
            "clinic_id": clinic,
            "from_date": str(d),
            "to_date": str(to or d),
            "consultation_type": ctype,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["slots"]


def setup(client, two_tenants):
    a = two_tenants["a"]
    admin, c1 = a["admin"], a["clinic"]["id"]
    doctor, dhead = make_doctor(client, admin, [c1])
    _, rec = make_user(client, admin, "rec@alpha.test", "receptionist", [c1])
    return admin, c1, doctor, dhead, rec


def test_slots_follow_schedule_and_clinic_timezone(client, two_tenants):
    admin, c1, doctor, _, _ = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1, breaks=[{"start": "10:00", "end": "10:30"}]))
    s = slots(client, admin, doctor, c1)
    assert [x["local_start"] for x in s] == ["09:00", "09:30", "10:30", "11:00", "11:30"]
    # clinic is in Asia/Kolkata: 09:00 local is 03:30 UTC
    assert s[0]["start_at"].startswith(f"{MON}T03:30:00")
    assert slots(client, admin, doctor, c1, MON + timedelta(days=1)) == []  # Tuesday: nothing scheduled


def test_schedule_validation_and_overlap(client, two_tenants):
    admin, c1, doctor, _, _ = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1, "09:00", "12:00"))
    add(client, admin, doctor, sched(c1, "11:00", "13:00"), 409)  # overlaps
    add(client, admin, doctor, sched(c1, "12:00", "13:00"))  # touching is fine
    add(client, admin, doctor, sched(c1, "12:00", "09:00", day=1), 422)
    add(
        client,
        admin,
        doctor,
        sched(c1, "09:00", "12:00", day=1, breaks=[{"start": "08:00", "end": "09:30"}]),
        422,
    )
    add(
        client,
        admin,
        doctor,
        sched(c1, "09:00", "12:00", day=1, consultation_types=["teleconsultation"]),
        422,
    )
    add(client, admin, doctor, sched(c1, "9am", "12:00", day=1), 422)
    # past/future windows for the same day do not collide
    add(client, admin, doctor, sched(c1, "09:00", "12:00", day=2, effective_to=str(MON)))
    add(
        client, admin, doctor, sched(c1, "09:00", "12:00", day=2, effective_from=str(MON + timedelta(days=1)))
    )


def test_doctor_cannot_work_two_clinics_at_once(client, two_tenants):
    a = two_tenants["a"]
    admin, c1 = a["admin"], a["clinic"]["id"]
    c2 = make_clinic(client, admin, "A2", "Second")["id"]
    doctor, _ = make_doctor(client, admin, [c1, c2])
    add(client, admin, doctor, sched(c1, "09:00", "12:00"))
    add(client, admin, doctor, sched(c2, "11:00", "14:00"), 409)
    add(client, admin, doctor, sched(c2, "12:00", "14:00"))


def test_leave_block_override_and_closure(client, two_tenants):
    admin, c1, doctor, _, _ = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1, "09:00", "11:00"))
    base = f"{API}/doctors/{doctor['id']}/exceptions"
    r = client.post(
        base,
        headers=admin,
        json={"kind": "block", "clinic_id": c1, "start_date": str(MON), "start": "09:30", "end": "10:00"},
    )
    assert r.status_code == 201, r.text
    assert [x["local_start"] for x in slots(client, admin, doctor, c1)] == ["09:00", "10:00", "10:30"]
    client.delete(f"{base}/{r.json()['id']}", headers=admin)
    leave = client.post(
        base,
        headers=admin,
        json={"kind": "leave", "start_date": str(MON), "end_date": str(MON), "reason": "Conference"},
    ).json()
    assert slots(client, admin, doctor, c1) == []
    client.delete(f"{base}/{leave['id']}", headers=admin)
    assert len(slots(client, admin, doctor, c1)) == 4
    ov = {
        "kind": "override",
        "clinic_id": c1,
        "start_date": str(MON),
        "windows": [{"start": "14:00", "end": "15:00"}],
    }
    assert client.post(base, headers=admin, json=ov).status_code == 201
    assert [x["local_start"] for x in slots(client, admin, doctor, c1)] == [
        "14:00",
        "14:15",
        "14:30",
        "14:45",
    ]  # clinic default 15
    # clinic closure removes everything for every doctor
    cl = client.post(
        f"{API}/clinics/{c1}/closures", headers=admin, json={"start_date": str(MON), "reason": "Holiday"}
    )
    assert cl.status_code == 201, cl.text
    assert slots(client, admin, doctor, c1) == []
    assert client.delete(f"{API}/clinics/{c1}/closures/{cl.json()['id']}", headers=admin).status_code == 204
    assert slots(client, admin, doctor, c1) != []


def test_clinic_operating_hours_clip_slots(client, two_tenants):
    admin, c1, doctor, _, _ = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1, "09:00", "12:00"))
    r = client.patch(
        f"{API}/clinics/{c1}",
        headers=admin,
        json={"operating_hours": {"mon": [{"open": "10:00", "close": "11:00"}]}},
    )
    assert r.status_code == 200, r.text
    assert [x["local_start"] for x in slots(client, admin, doctor, c1)] == ["10:00", "10:30"]
    assert slots(client, admin, doctor, c1, MON + timedelta(days=7)) != []  # next Monday also open
    client.patch(
        f"{API}/clinics/{c1}",
        headers=admin,
        json={"operating_hours": {"tue": [{"open": "10:00", "close": "11:00"}]}},
    )
    assert slots(client, admin, doctor, c1) == []  # Monday no longer listed: closed


def test_hold_confirm_release_and_double_booking(client, two_tenants):
    admin, c1, doctor, _, rec = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1))
    first = slots(client, rec, doctor, c1)[0]
    body = {"doctor_id": doctor["id"], "clinic_id": c1, "start_at": first["start_at"]}
    held = client.post(f"{API}/reservations", headers=rec, json=body)
    assert held.status_code == 201, held.text
    assert held.json()["status"] == "held"
    # the slot disappears and cannot be held again
    assert first["start_at"] not in [s["start_at"] for s in slots(client, rec, doctor, c1)]
    assert client.post(f"{API}/reservations", headers=admin, json=body).status_code == 409
    # confirming needs a registered patient
    rid = held.json()["id"]
    assert client.post(f"{API}/reservations/{rid}/confirm", headers=rec, json={}).status_code == 422
    _, profile = register_patient(client)
    assert (
        client.post(
            f"{API}/reservations/{rid}/confirm", headers=rec, json={"patient_id": profile["id"]}
        ).status_code
        == 422
    )  # not registered here
    # releasing frees the slot again
    assert client.post(f"{API}/reservations/{rid}/release", headers=rec).json()["status"] == "released"
    assert first["start_at"] in [s["start_at"] for s in slots(client, rec, doctor, c1)]


def test_expired_hold_frees_slot_and_cannot_be_confirmed(client, two_tenants, db):
    from sqlalchemy import text

    admin, c1, doctor, _, rec = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1))
    first = slots(client, rec, doctor, c1)[0]
    held = client.post(
        f"{API}/reservations",
        headers=rec,
        json={"doctor_id": doctor["id"], "clinic_id": c1, "start_at": first["start_at"]},
    ).json()
    db.execute(text("UPDATE slot_reservations SET held_until = now() - interval '1 minute'"))
    db.commit()
    assert client.post(f"{API}/reservations/{held['id']}/confirm", headers=rec, json={}).status_code == 409
    assert first["start_at"] in [s["start_at"] for s in slots(client, rec, doctor, c1)]


def test_db_constraint_blocks_overlap_across_clinics(client, two_tenants, db):
    """Even bypassing the API, a doctor cannot hold two overlapping slots at two clinics."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    a = two_tenants["a"]
    admin, c1 = a["admin"], a["clinic"]["id"]
    c2 = make_clinic(client, admin, "A2", "Second")["id"]
    doctor, _ = make_doctor(client, admin, [c1, c2])
    ins = text(
        "INSERT INTO slot_reservations (id, tenant_id, clinic_id, doctor_id, start_at, end_at, consultation_type, status) "
        "SELECT gen_random_uuid(), tenant_id, :c, id, :s, :e, 'in_person', 'booked' FROM doctor_profiles WHERE id = :d"
    )
    p = {"d": doctor["id"], "s": "2031-01-01T10:00:00Z", "e": "2031-01-01T10:30:00Z"}
    db.execute(ins, {**p, "c": c1})
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(ins, {**p, "c": c2, "s": "2031-01-01T10:15:00Z"})
        db.commit()
    db.rollback()
    db.execute(
        ins, {**p, "c": c2, "s": "2031-01-01T10:30:00Z", "e": "2031-01-01T11:00:00Z"}
    )  # adjacent is fine
    db.commit()


def _book(client, admin, rec, doctor, c1, patient_id):
    first = slots(client, rec, doctor, c1)[0]
    r = client.post(
        f"{API}/reservations",
        headers=rec,
        json={
            "doctor_id": doctor["id"],
            "clinic_id": c1,
            "start_at": first["start_at"],
            "patient_id": patient_id,
        },
    )
    assert r.status_code == 201, r.text
    assert (
        client.post(f"{API}/reservations/{r.json()['id']}/confirm", headers=rec, json={}).status_code == 200
    )
    return r.json()


def test_change_that_strands_a_booking_is_refused_unless_forced(client, two_tenants, db):
    from sqlalchemy import text

    admin, c1, doctor, _, rec = setup(client, two_tenants)
    row = add(client, admin, doctor, sched(c1, "09:00", "12:00"))
    pid = None
    # register a patient directly at the clinic (data setup, not under test)
    _, profile = register_patient(client)
    pid = profile["id"]
    db.execute(
        text(
            "INSERT INTO clinic_registrations (id, tenant_id, clinic_id, patient_id, clinic_patient_number, source) "
            "SELECT gen_random_uuid(), tenant_id, id, :p, 'T-1', 'staff' FROM clinics WHERE id = :c"
        ),
        {"p": pid, "c": c1},
    )
    db.commit()
    booked = _book(client, admin, rec, doctor, c1, pid)
    day = booked["start_at"][:10]
    # narrowing the hours so the 09:00 booking falls outside is refused with the affected bookings listed
    r = client.patch(
        f"{API}/doctors/{doctor['id']}/schedules/{row['id']}", headers=admin, json={"start": "10:00"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "schedule_conflict", r.text
    assert r.json()["error"]["details"]["reservations"][0]["id"] == booked["id"]
    # leave over that day is refused too
    leave = {"kind": "leave", "start_date": day}
    assert (
        client.post(f"{API}/doctors/{doctor['id']}/exceptions", headers=admin, json=leave).status_code == 409
    )
    # forcing goes through and flags the booking for a human
    leave["force"] = True
    assert (
        client.post(f"{API}/doctors/{doctor['id']}/exceptions", headers=admin, json=leave).status_code == 201
    )
    flagged = client.get(f"{API}/reservations", headers=rec, params={"needs_attention": "true"}).json()
    assert [x["id"] for x in flagged] == [booked["id"]]


def test_emergency_leave_never_blocks_but_flags(client, two_tenants, db):
    from sqlalchemy import text

    admin, c1, doctor, _, rec = setup(client, two_tenants)
    add(client, admin, doctor, sched(c1))
    _, profile = register_patient(client)
    db.execute(
        text(
            "INSERT INTO clinic_registrations (id, tenant_id, clinic_id, patient_id, clinic_patient_number, source) SELECT gen_random_uuid(), tenant_id, id, :p, 'T-1', 'staff' FROM clinics WHERE id = :c"
        ),
        {"p": profile["id"], "c": c1},
    )
    db.commit()
    booked = _book(client, admin, rec, doctor, c1, profile["id"])
    r = client.post(
        f"{API}/doctors/{doctor['id']}/exceptions",
        headers=admin,
        json={"kind": "emergency", "start_date": booked["start_at"][:10]},
    )
    assert r.status_code == 201, r.text
    assert (
        client.get(f"{API}/reservations", headers=rec, params={"needs_attention": "true"}).json()[0]["id"]
        == booked["id"]
    )


def test_permissions_and_tenant_isolation(client, two_tenants):
    admin, c1, doctor, dhead, rec = setup(client, two_tenants)
    b_admin = two_tenants["b"]["admin"]
    row = add(client, admin, doctor, sched(c1))
    # the doctor manages their own schedule; a receptionist may not
    assert (
        client.post(
            f"{API}/doctors/{doctor['id']}/schedules", headers=dhead, json=sched(c1, day=1)
        ).status_code
        == 201
    )
    assert (
        client.post(f"{API}/doctors/{doctor['id']}/schedules", headers=rec, json=sched(c1, day=2)).status_code
        == 403
    )
    assert (
        client.post(f"{API}/clinics/{c1}/closures", headers=dhead, json={"start_date": str(MON)}).status_code
        == 403
    )
    assert (
        client.post(f"{API}/clinics/{c1}/closures", headers=rec, json={"start_date": str(MON)}).status_code
        == 403
    )
    # another doctor cannot touch this doctor's schedule
    other, ohead = make_doctor(
        client,
        admin,
        [c1],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9", "year": 2010},
    )
    assert client.patch(
        f"{API}/doctors/{doctor['id']}/schedules/{row['id']}", headers=ohead, json={"start": "09:30"}
    ).status_code in (403, 404)
    assert client.post(
        f"{API}/doctors/{doctor['id']}/exceptions",
        headers=ohead,
        json={"kind": "leave", "start_date": str(MON)},
    ).status_code in (403, 404)
    # receptionists can read availability but not manage it; tenant B sees nothing
    assert slots(client, rec, doctor, c1) != []
    for url in (
        f"/doctors/{doctor['id']}/schedules",
        f"/doctors/{doctor['id']}/exceptions",
        f"/clinics/{c1}/closures",
    ):
        assert client.get(API + url, headers=b_admin).status_code == 404
    assert (
        client.post(
            f"{API}/reservations",
            headers=b_admin,
            json={"doctor_id": doctor["id"], "clinic_id": c1, "start_at": "2031-01-04T04:00:00Z"},
        ).status_code
        == 404
    )
    assert (
        client.post(f"{API}/doctors/{doctor['id']}/schedules", headers=b_admin, json=sched(c1)).status_code
        == 404
    )


def test_schedule_requires_active_association_and_type(client, two_tenants):
    a = two_tenants["a"]
    admin, c1 = a["admin"], a["clinic"]["id"]
    c2 = make_clinic(client, admin, "A2", "Second")["id"]
    doctor, _ = make_doctor(client, admin, [c1])
    add(client, admin, doctor, sched(c2), 422)  # not associated with clinic 2
    add(client, admin, doctor, sched(c1, consultation_types=["teleconsultation"]), 422)
    r = client.get(
        f"{API}/doctors/{doctor['id']}/availability",
        headers=admin,
        params={"clinic_id": c2, "from_date": str(MON)},
    )
    assert r.status_code == 200 and r.json()["slots"] == []
    bad = client.get(
        f"{API}/doctors/{doctor['id']}/availability",
        headers=admin,
        params={"clinic_id": c1, "from_date": str(MON), "to_date": str(MON + timedelta(days=60))},
    )
    assert bad.status_code == 422


def test_timezone_other_than_india(client, two_tenants):
    admin, c1, doctor, _, _ = setup(client, two_tenants)
    client.patch(f"{API}/clinics/{c1}", headers=admin, json={"timezone": "America/New_York"})
    add(client, admin, doctor, sched(c1, "09:00", "10:00"))
    s = slots(client, admin, doctor, c1)
    local = ZoneInfo("America/New_York")
    from datetime import datetime

    assert datetime.fromisoformat(s[0]["start_at"]).astimezone(local).strftime("%H:%M") == "09:00"


def test_availability_says_when_the_doctor_has_no_working_hours(client, two_tenants):
    admin, c1, doctor, _, _ = setup(client, two_tenants)

    def has_hours():
        r = client.get(
            f"{API}/doctors/{doctor['id']}/availability",
            headers=admin,
            params={"clinic_id": c1, "from_date": str(MON)},
        )
        assert r.status_code == 200, r.text
        return r.json()["has_working_hours"]

    assert has_hours() is False
    add(client, admin, doctor, sched(c1))
    assert has_hours() is True
