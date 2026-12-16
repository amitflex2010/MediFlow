from sqlalchemy import text

from tests.conftest import make_doctor, register_patient
from tests.test_appointments import API, body, free_slots, move_to_today, sched, status, world

PAT2 = {"first_name": "Ravi", "email": "ravi@pat.test", "mobile": "9876500002", "date_of_birth": "1985-02-02"}


SECOND = {
    "email": "dr2@alpha.test",
    "full_name": "Dr Second",
    "phone": "9800000002",
    "registration": {"council": "Karnataka Medical Council", "number": "KMC-777", "year": 2010},
}


def book_today(client, w, who, slot, minutes, db):
    pat, prof = who
    r = client.post(f"{API}/appointments", headers=pat, json=body(w, slot, patient_id=prof["id"]))
    assert r.status_code == 201, r.text
    move_to_today(db, r.json()["id"], minutes)
    return r.json()


def dash(client, headers, expect=200, **params):
    r = client.get(f"{API}/doctor/dashboard", headers=headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


def chart(client, headers, appt_id, expect=200):
    r = client.get(f"{API}/appointments/{appt_id}/chart", headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def day(client, two_tenants, db, minutes=5):
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    a = book_today(client, w, (w["pat"], w["profile"]), slot, minutes, db)
    return w, a


# ---------------- dashboard ----------------


def test_dashboard_groups_the_doctors_day_and_filters(client, two_tenants, db):
    w = world(client, two_tenants)
    slots = free_slots(client, w["pat"], w)
    people = [(w["pat"], w["profile"]), register_patient(client, **PAT2)]
    a = [book_today(client, w, people[i], slots[i], (5, 60)[i], db) for i in range(2)]
    d = dash(client, w["dhead"])
    assert d["totals"]["total"] == 2 and d["totals"]["confirmed"] == 2
    assert [x["reference"] for x in d["appointments"]] == [a[0]["reference"], a[1]["reference"]]
    assert d["waiting"] == [] and d["in_consultation"] == []

    status(client, w["rec"], a[1]["id"], "checked_in")
    status(client, w["rec"], a[0]["id"], "checked_in")
    d = dash(client, w["dhead"])
    assert len(d["waiting"]) == 2
    assert d["waiting"][0]["queue_number"] == 1 and d["waiting"][0]["reference"] == a[1]["reference"]

    status(client, w["dhead"], a[1]["id"], "in_consultation")
    d = dash(client, w["dhead"])
    assert [x["reference"] for x in d["in_consultation"]] == [a[1]["reference"]]
    assert d["totals"]["in_consultation"] == 1 and d["totals"]["waiting"] + d["totals"]["checked_in"] == 1
    only = dash(client, w["dhead"], status="in_consultation")
    assert [x["reference"] for x in only["appointments"]] == [a[1]["reference"]]
    assert dash(client, w["dhead"], clinic_id=w["c1"])["totals"]["total"] == 2


def test_dashboard_is_the_doctors_own_and_for_doctors_only(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    other, ohead = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    assert dash(client, ohead)["totals"]["total"] == 0  # another doctor at the same clinic sees none of it
    assert dash(client, w["rec"], 403)["error"]["code"] == "forbidden"
    assert dash(client, w["pat"], 403)["error"]["code"] == "forbidden"
    assert dash(client, two_tenants["b"]["admin"], 403)["error"]["code"] == "forbidden"
    assert w["dhead"] and a


def test_doctor_actions_follow_the_lifecycle(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    row = dash(client, w["dhead"])["appointments"][0]
    assert "in_consultation" not in row["actions"]  # not checked in yet
    status(client, w["rec"], a["id"], "checked_in")
    row = dash(client, w["dhead"])["appointments"][0]
    assert "in_consultation" in row["actions"] and row["chart_available"]
    status(client, w["dhead"], a["id"], "in_consultation")
    assert "completed" in dash(client, w["dhead"])["appointments"][0]["actions"]
    done = status(client, w["dhead"], a["id"], "completed")
    assert done["status"] == "completed"
    assert dash(client, w["dhead"])["totals"]["completed"] == 1


def test_doctor_no_show_needs_the_slot_to_pass_and_a_reason(client, two_tenants, db):
    w, a = day(client, two_tenants, db, minutes=90)  # slot still ahead
    assert "no_show" not in dash(client, w["dhead"])["appointments"][0]["actions"]
    move_to_today(db, a["id"], -45)
    assert "no_show" in dash(client, w["dhead"])["appointments"][0]["actions"]
    assert status(client, w["dhead"], a["id"], "no_show", 422)["error"]["code"] == "reason_required"
    ok = status(client, w["dhead"], a["id"], "no_show", reason="Did not arrive after 45 minutes")
    assert ok["status"] == "no_show"


# ---------------- chart ----------------


def test_chart_opens_from_the_appointment_with_context_and_is_audited(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    status(client, w["rec"], a["id"], "checked_in")
    c = chart(client, w["dhead"], a["id"])
    assert c["patient"]["id"] == w["profile"]["id"] and c["patient"]["clinic_patient_number"]
    assert c["appointment"]["status"] == "checked_in" and c["appointment"]["queue_number"] == 1
    assert c["appointment"]["waiting_position"] == 1 and c["appointment"]["clinic_name"]
    keys = {s["key"]: s for s in c["sections"]}
    assert keys["visits"]["available"] and keys["visits"]["entries"] == []
    assert keys["prescriptions"]["available"] and keys["reports"]["available"]
    assert c["cross_clinic"]["consent_active"] is False
    n = db.execute(
        text("select count(*) from audit_events where action = 'chart.view' and resource_id = :p"),
        {"p": w["profile"]["id"]},
    ).scalar()
    assert n == 1


def test_chart_shows_patient_reported_alerts_with_their_source(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    r = client.patch(
        f"{API}/me/patients/{w['profile']['id']}",
        headers=w["pat"],
        json={"health_profile": {"known_allergies": "Penicillin", "chronic_conditions": "Asthma"}},
    )
    assert r.status_code == 200, r.text
    c = chart(client, w["dhead"], a["id"])
    kinds = {x["kind"]: x for x in c["alerts"]}
    assert kinds["allergy"]["text"] == "Penicillin" and kinds["allergy"]["source"]["type"] == "patient"
    assert kinds["condition"]["text"] == "Asthma"


def test_chart_is_refused_to_everyone_but_the_treating_doctor(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    _, ohead = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    assert (
        chart(client, ohead, a["id"], 404)["error"]["code"] == "not_found"
    )  # same clinic, not their patient
    assert chart(client, w["rec"], a["id"], 403)["error"]["code"] == "forbidden"
    assert chart(client, w["pat"], a["id"], 403)["error"]["code"] == "forbidden"
    assert chart(client, w["admin"], a["id"], 403)["error"]["code"] == "forbidden"
    assert chart(client, two_tenants["b"]["admin"], a["id"], 403)["error"]["code"] == "forbidden"


def test_chart_requires_a_live_appointment(client, two_tenants, db):
    w, a = day(client, two_tenants, db, minutes=600)
    r = client.post(
        f"{API}/appointments/{a['id']}/cancel", headers=w["pat"], json={"reason": "cannot make it"}
    )
    assert r.status_code == 200, r.text
    assert chart(client, w["dhead"], a["id"], 409)["error"]["code"] == "chart_unavailable"


def test_chart_by_patient_needs_a_treatment_relationship_at_that_clinic(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    pid = w["profile"]["id"]
    ok = client.get(f"{API}/patients/{pid}/chart", headers=w["dhead"], params={"clinic_id": w["c1"]})
    assert ok.status_code == 200 and ok.json()["appointment"] is None
    other_clinic = two_tenants["b"]["clinic"]["id"]
    no = client.get(f"{API}/patients/{pid}/chart", headers=w["dhead"], params={"clinic_id": other_clinic})
    assert no.status_code == 404
    _, ohead = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    assert (
        client.get(f"{API}/patients/{pid}/chart", headers=ohead, params={"clinic_id": w["c1"]}).status_code
        == 404
    )
    assert a


# ---------------- cross-clinic records and consent ----------------


def visit_elsewhere(client, two_tenants, db, w):
    """The same patient completes a visit at tenant B's clinic."""
    b = two_tenants["b"]
    cb = b["clinic"]["id"]
    doc, dheadb = make_doctor(client, b["admin"], [cb], **{**SECOND, "email": "dr@bravo.test"})
    assert (
        client.post(
            f"{API}/doctors/{doc['id']}/verification", headers=b["admin"], json={"status": "verified"}
        ).status_code
        == 200
    )
    assert (
        client.post(f"{API}/doctors/{doc['id']}/schedules", headers=b["admin"], json=sched(cb)).status_code
        == 201
    )
    wb = {**w, "doctor": doc, "c1": cb}
    slot = free_slots(client, w["pat"], wb)[0]
    r = client.post(f"{API}/appointments", headers=w["pat"], json=body(wb, slot))
    assert r.status_code == 201, r.text
    appt = r.json()
    move_to_today(db, appt["id"], -300)
    db.execute(text("update appointments set status = 'completed' where id = :i"), {"i": appt["id"]})
    db.commit()
    return appt, cb


def test_other_clinics_records_need_the_patients_consent(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    elsewhere, cb = visit_elsewhere(client, two_tenants, db, w)
    pid = w["profile"]["id"]

    c = chart(client, w["dhead"], a["id"])
    assert [e["id"] for e in next(s for s in c["sections"] if s["key"] == "visits")["entries"]] == []

    r = client.post(
        f"{API}/me/patients/{pid}/consents",
        headers=w["pat"],
        json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
    )
    assert r.status_code == 201, r.text
    consent = r.json()
    assert consent["active"] and consent["clinic_id"] == w["c1"]
    c = chart(client, w["dhead"], a["id"])
    entries = next(s for s in c["sections"] if s["key"] == "visits")["entries"]
    assert [e["id"] for e in entries] == [elsewhere["id"]]
    e = entries[0]
    assert e["via_consent"] is True and e["source"]["clinic_id"] == cb and e["source"]["organisation"]
    assert e["author"]["name"] and e["occurred_at"]
    assert c["cross_clinic"]["consent_active"] is True

    gone = client.delete(f"{API}/me/patients/{pid}/consents/{consent['id']}", headers=w["pat"])
    assert gone.status_code == 200 and gone.json()["active"] is False
    c = chart(client, w["dhead"], a["id"])
    assert next(s for s in c["sections"] if s["key"] == "visits")["entries"] == []
    actions = {
        r[0]
        for r in db.execute(text("select action from audit_events where resource_id = :p"), {"p": pid}).all()
    }
    assert {"consent.grant", "consent.revoke"} <= actions


def test_expired_consent_gives_no_access(client, two_tenants, db):
    w, a = day(client, two_tenants, db)
    visit_elsewhere(client, two_tenants, db, w)
    pid = w["profile"]["id"]
    r = client.post(
        f"{API}/me/patients/{pid}/consents",
        headers=w["pat"],
        json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
    )
    assert r.status_code == 201
    db.execute(
        text(
            "update record_consents set created_at = now() - interval '2 days', expires_at = now() - interval '1 day'"
        )
    )
    db.commit()
    assert chart(client, w["dhead"], a["id"])["cross_clinic"]["consent_active"] is False
    past = client.post(
        f"{API}/me/patients/{pid}/consents",
        headers=w["pat"],
        json={"clinic_id": w["c1"], "purpose": "Ongoing care", "expires_at": "2020-01-01T00:00:00Z"},
    )
    assert past.status_code == 422


def test_only_the_patient_manages_consent(client, two_tenants, db):
    w, _ = day(client, two_tenants, db)
    pid = w["profile"]["id"]
    for who in (w["rec"], w["dhead"], w["admin"]):
        assert (
            client.post(
                f"{API}/me/patients/{pid}/consents",
                headers=who,
                json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
            ).status_code
            == 403
        )
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    r = client.post(
        f"{API}/me/patients/{pid}/consents",
        headers=stranger,
        json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
    )
    assert r.status_code == 404
    assert client.get(f"{API}/me/patients/{pid}/consents", headers=stranger).status_code == 404


def test_a_new_grant_replaces_the_previous_one(client, two_tenants, db):
    w, _ = day(client, two_tenants, db)
    pid = w["profile"]["id"]
    for _ in range(2):
        assert (
            client.post(
                f"{API}/me/patients/{pid}/consents",
                headers=w["pat"],
                json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
            ).status_code
            == 201
        )
    rows = client.get(f"{API}/me/patients/{pid}/consents", headers=w["pat"]).json()
    assert len(rows) == 2 and sum(r["active"] for r in rows) == 1
