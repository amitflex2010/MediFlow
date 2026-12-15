from sqlalchemy import text

from app.core.permissions import ROLE_PERMISSIONS, Perm, Role
from tests.conftest import make_clinic, make_doctor, make_user, register_patient
from tests.test_appointments import API, body, free_slots, move_to_today, status, world

PAT2 = {"first_name": "Ravi", "email": "ravi@pat.test", "mobile": "9876500002", "date_of_birth": "1985-02-02"}
PAT3 = {"first_name": "Mina", "email": "mina@pat.test", "mobile": "9876500003", "date_of_birth": "1979-07-07"}


def book_for(client, w, who, slot, offset_minutes, db):
    """Books a slot for `who` then shifts it to today (so the day-of rules can be exercised)."""
    pat, prof = who
    r = client.post(f"{API}/appointments", headers=pat, json=body(w, slot, patient_id=prof["id"]))
    assert r.status_code == 201, r.text
    appt = r.json()
    move_to_today(db, appt["id"], offset_minutes)
    return appt


def queue(client, headers, **params):
    r = client.get(f"{API}/queue", headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def trio(client, two_tenants, db, offsets=(5, 60, -40), **kw):
    """World plus three patients with appointments today at the given minutes from now."""
    w = world(client, two_tenants, **kw)
    slots = free_slots(client, w["pat"], w)
    people = [(w["pat"], w["profile"])] + [register_patient(client, **x) for x in (PAT2, PAT3)]
    appts = [book_for(client, w, people[i], slots[i], offsets[i], db) for i in range(3)]
    return w, people, appts


# ---------------- check-in and queue ----------------


def test_check_in_assigns_queue_numbers_in_arrival_order_and_records_arrival(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    assert queue(client, w["rec"])["doctors"][0]["still_expected"] == 3
    # the late patient (slot 20 min ago) arrives first, the early one (slot in an hour) second
    late = status(client, w["rec"], a[2]["id"], "checked_in")
    early = status(client, w["rec"], a[1]["id"], "checked_in")
    on_time = status(client, w["rec"], a[0]["id"], "checked_in")
    assert (late["queue_number"], early["queue_number"], on_time["queue_number"]) == (1, 2, 3)
    assert (late["arrival"], early["arrival"], on_time["arrival"]) == ("late", "early", "on_time")
    assert late["queue_state"] == "waiting" and late["checked_in_at"]
    q = queue(client, w["rec"])["doctors"][0]
    assert [x["reference"] for x in q["waiting"]] == [a[2]["reference"], a[1]["reference"], a[0]["reference"]]
    assert [x["position"] for x in q["waiting"]] == [1, 2, 3] and q["still_expected"] == 0


def test_duplicate_check_in_is_refused_and_keeps_its_place(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    first = status(client, w["rec"], a[0]["id"], "checked_in")
    again = status(client, w["rec"], a[0]["id"], "checked_in", 409)
    assert again["error"]["code"] == "invalid_transition"
    assert [x["queue_number"] for x in queue(client, w["rec"])["doctors"][0]["waiting"]] == [
        first["queue_number"]
    ]


def test_numbers_restart_per_doctor(client, two_tenants, db):
    w, people, a = trio(client, two_tenants, db)
    doc2, _ = make_doctor(
        client,
        w["admin"],
        [w["c1"]],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9", "year": 2010},
    )
    client.post(f"{API}/doctors/{doc2['id']}/verification", headers=w["admin"], json={"status": "verified"})
    from tests.test_appointments import sched

    client.post(f"{API}/doctors/{doc2['id']}/schedules", headers=w["admin"], json=sched(w["c1"]))
    slot = client.get(
        f"{API}/doctors/{doc2['id']}/availability",
        headers=w["rec"],
        params={
            "clinic_id": w["c1"],
            "from_date": str(__import__("tests.test_appointments", fromlist=["MON"]).MON),
        },
    ).json()["slots"][5]
    pat4, prof4 = register_patient(
        client, first_name="Tara", email="tara@pat.test", mobile="9876500004", date_of_birth="1990-09-09"
    )
    r = client.post(
        f"{API}/appointments", headers=pat4, json=body(w, slot, patient_id=prof4["id"], doctor_id=doc2["id"])
    )
    assert r.status_code == 201, r.text
    move_to_today(db, r.json()["id"], 15)
    status(client, w["rec"], a[0]["id"], "checked_in")
    assert status(client, w["rec"], r.json()["id"], "checked_in")["queue_number"] == 1  # their own queue
    doctors = queue(client, w["rec"])["doctors"]
    assert len(doctors) == 2


def test_reverse_check_in_needs_reason_and_leaves_the_queue(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    status(client, w["rec"], a[0]["id"], "checked_in")
    status(client, w["rec"], a[1]["id"], "checked_in")
    status(client, w["rec"], a[0]["id"], "confirmed", 422)  # reason required
    back = status(client, w["rec"], a[0]["id"], "confirmed", reason="Checked in by mistake")
    assert back["status"] == "confirmed" and back["queue_number"] is None and back["checked_in_at"] is None
    q = queue(client, w["rec"])["doctors"][0]
    assert [x["reference"] for x in q["waiting"]] == [a[1]["reference"]] and q["still_expected"] == 2
    assert (
        status(client, w["rec"], a[0]["id"], "checked_in")["queue_number"] == 3
    )  # a fresh number, not a reused one
    hist = client.get(f"{API}/appointments/{a[0]['id']}", headers=w["rec"]).json()["history"]
    assert [h["to_status"] for h in hist][-3:] == ["checked_in", "confirmed", "checked_in"]
    assert hist[-2]["reason"] == "Checked in by mistake"
    # a patient who is already with the doctor cannot be reversed
    status(client, w["dhead"], a[1]["id"], "in_consultation")
    status(client, w["rec"], a[1]["id"], "confirmed", 409, reason="too late for that now")


# ---------------- calling, priority, consultation ----------------


def test_doctor_calls_next_and_priority_jumps_the_line(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    for x in (a[0], a[1], a[2]):
        status(client, w["rec"], x["id"], "checked_in")
    call = lambda h, **extra: client.post(
        f"{API}/queue/call-next", headers=h, json={"clinic_id": w["c1"], **extra}
    )  # noqa: E731
    first = call(w["dhead"])
    assert (
        first.status_code == 200
        and first.json()["id"] == a[0]["id"]
        and first.json()["queue_state"] == "called"
    )
    assert call(w["dhead"]).json()["id"] == a[0]["id"]  # idempotent: nobody is skipped
    # priority: reason needed; receptionists cannot, the doctor and admin can; every change is recorded
    pr = lambda h, i, **b: client.post(
        f"{API}/appointments/{a[i]['id']}/queue", headers=h, json={"action": "prioritize", **b}
    )  # noqa: E731
    assert pr(w["rec"], 2, reason="Chest pain").status_code == 403
    assert pr(w["dhead"], 2).status_code == 422
    done = pr(w["admin"], 2, reason="Chest pain")
    assert done.status_code == 200 and done.json()["priority"] is True
    q = queue(client, w["dhead"])["doctors"][0]["waiting"]
    assert [x["reference"] for x in q][:1] == [a[2]["reference"]] and q[0]["priority_reason"] == "Chest pain"
    # first patient was already called; withdrawing the call lets the priority patient be next
    client.post(f"{API}/appointments/{a[0]['id']}/queue", headers=w["rec"], json={"action": "uncall"})
    assert call(w["dhead"]).json()["id"] == a[2]["id"]
    events = [
        h["event"] for h in client.get(f"{API}/appointments/{a[2]['id']}", headers=w["rec"]).json()["history"]
    ]
    assert "priority" in events and "queue" in events
    audit = client.get(f"{API}/audit-events", headers=w["admin"], params={"action": "queue.priority"})
    assert audit.status_code in (200, 404)
    # staff may call for a named doctor; a doctor cannot call someone else's queue
    assert call(w["rec"]).status_code == 422
    assert call(w["rec"], doctor_id=w["doctor"]["id"]).status_code == 200


def test_consultation_flow_updates_both_views_and_blocks_double_consult(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    for x in a[:2]:
        status(client, w["rec"], x["id"], "checked_in")
    status(client, w["dhead"], a[0]["id"], "in_consultation")
    status(client, w["dhead"], a[1]["id"], "in_consultation", 409)  # doctor is busy
    for headers in (w["rec"], w["dhead"]):  # the same picture for both roles
        q = queue(client, headers)["doctors"][0]
        assert [x["reference"] for x in q["in_consultation"]] == [a[0]["reference"]]
        assert [x["reference"] for x in q["waiting"]] == [a[1]["reference"]] and q["waiting"][0][
            "position"
        ] == 1
    status(client, w["dhead"], a[0]["id"], "completed")
    q = queue(client, w["rec"])["doctors"][0]
    assert q["completed_today"] == 1 and q["in_consultation"] == []
    status(client, w["dhead"], a[1]["id"], "in_consultation")  # now free


def test_queue_visibility(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    status(client, w["rec"], a[0]["id"], "checked_in")
    other_doc, ohead = make_doctor(
        client,
        w["admin"],
        [w["c1"]],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9", "year": 2010},
    )
    assert queue(client, ohead)["doctors"] == []  # another doctor sees none of this queue
    c2 = make_clinic(client, two_tenants["a"]["admin"], "A2", "Second")["id"]
    _, rec2 = make_user(client, two_tenants["a"]["admin"], "rec2@alpha.test", "receptionist", [c2])
    assert queue(client, rec2)["doctors"] == []
    assert queue(client, two_tenants["b"]["admin"])["doctors"] == []
    assert client.get(f"{API}/queue", headers=w["pat"]).status_code == 403
    assert (
        client.post(
            f"{API}/queue/call-next",
            headers=ohead,
            json={"clinic_id": w["c1"], "doctor_id": w["doctor"]["id"]},
        ).status_code
        == 403
    )


# ---------------- dashboard ----------------


def test_dashboard_counts_and_doctor_wise_schedule(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    status(client, w["rec"], a[0]["id"], "checked_in")
    status(client, w["rec"], a[2]["id"], "checked_in")
    status(client, w["rec"], a[2]["id"], "waiting")
    status(client, w["dhead"], a[0]["id"], "in_consultation")
    status(client, w["dhead"], a[0]["id"], "completed")
    d = client.get(f"{API}/front-desk/dashboard", headers=w["rec"])
    assert d.status_code == 200, d.text
    d = d.json()
    t = d["totals"]
    assert (t["total"], t["completed"], t["waiting"], t["confirmed"]) == (3, 1, 1, 1)
    assert [x["reference"] for x in d["upcoming"]] == [a[1]["reference"]]
    assert len(d["doctors"]) == 1 and d["doctors"][0]["queue_length"] == 1
    assert d["doctors"][0]["counts"] == {"completed": 1, "waiting": 1, "confirmed": 1}
    assert d["average_wait_minutes"] is not None
    assert client.get(f"{API}/front-desk/dashboard", headers=w["dhead"]).status_code == 403
    assert client.get(f"{API}/front-desk/dashboard", headers=w["pat"]).status_code == 403
    assert (
        client.get(f"{API}/front-desk/dashboard", headers=two_tenants["b"]["admin"]).json()["totals"]["total"]
        == 0
    )


# ---------------- notes ----------------


def test_operational_notes(client, two_tenants, db):
    w, _, a = trio(client, two_tenants, db)
    n = client.post(
        f"{API}/appointments/{a[0]['id']}/notes", headers=w["rec"], json={"note": "Caller says running late"}
    )
    assert n.status_code == 201 and n.json()["author_name"]
    assert [
        x["note"] for x in client.get(f"{API}/appointments/{a[0]['id']}/notes", headers=w["dhead"]).json()
    ] == ["Caller says running late"]
    assert (
        client.post(
            f"{API}/appointments/{a[0]['id']}/notes", headers=w["dhead"], json={"note": "x"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/appointments/{a[0]['id']}/notes", headers=w["pat"], json={"note": "x"}
        ).status_code
        == 403
    )
    assert client.get(f"{API}/appointments/{a[0]['id']}/notes", headers=w["pat"]).status_code == 403
    assert (
        client.get(f"{API}/appointments/{a[0]['id']}/notes", headers=two_tenants["b"]["admin"]).status_code
        == 404
    )
    import pytest
    from sqlalchemy.exc import DBAPIError

    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE appointment_notes SET note = 'edited'"))
        db.commit()
    db.rollback()


# ---------------- patient operations ----------------


def test_staff_verify_contact_and_see_missing_fields(client, two_tenants):
    w = world(client, two_tenants)
    pid = w["profile"]["id"]
    base = f"{API}/clinics/{w['c1']}/patients/{pid}"
    client.post(
        f"{API}/clinics/{w['c1']}/patients/register-existing", headers=w["rec"], json={"patient_id": pid}
    )
    detail = client.get(base, headers=w["rec"]).json()
    assert detail["mobile_verified"] is False and "address" in detail["missing_fields"]
    assert detail["health_profile"] is None  # clinical data stays hidden from the front desk
    req = client.post(f"{base}/verify/request", headers=w["rec"], json={"channel": "mobile"})
    assert req.status_code == 200, req.text
    code = req.json()["dev_code"]
    assert (
        client.post(
            f"{base}/verify/confirm",
            headers=w["rec"],
            json={"channel": "mobile", "code": "000000" if code != "000000" else "111111"},
        ).status_code
        == 400
    )
    ok = client.post(f"{base}/verify/confirm", headers=w["rec"], json={"channel": "mobile", "code": code})
    assert ok.status_code == 200 and ok.json()["mobile_verified"] is True
    # completing missing information
    upd = client.patch(
        base,
        headers=w["rec"],
        json={
            "address": {"line1": "12 MG Road", "city": "Pune"},
            "emergency_contact": {"name": "Sam", "phone": "9876500009"},
        },
    )
    assert upd.status_code == 200, upd.text
    assert client.get(base, headers=w["rec"]).json()["missing_fields"] == []
    # staff of another clinic cannot verify a patient who is not registered with them
    c2 = make_clinic(client, two_tenants["a"]["admin"], "A2", "Second")["id"]
    _, rec2 = make_user(client, two_tenants["a"]["admin"], "rec2@alpha.test", "receptionist", [c2])
    assert (
        client.post(
            f"{API}/clinics/{c2}/patients/{pid}/verify/request", headers=rec2, json={"channel": "mobile"}
        ).status_code
        == 404
    )


def test_front_desk_roles_have_no_clinical_permissions():
    assert Perm.CLINICAL_READ not in ROLE_PERMISSIONS[Role.RECEPTIONIST]
    assert Perm.CLINICAL_READ not in ROLE_PERMISSIONS[Role.CLINIC_ADMIN]
    assert Perm.QUEUE_PRIORITY not in ROLE_PERMISSIONS[Role.RECEPTIONIST]
    assert Perm.CLINICAL_READ in ROLE_PERMISSIONS[Role.DOCTOR]
