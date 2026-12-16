import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import make_doctor
from tests.test_appointments import API, free_slots, status, world
from tests.test_doctor_workspace import SECOND, book_today, chart

DX = "I10"


def in_room(client, two_tenants, db, minutes=5):
    """A patient checked in and with the doctor; returns (world, appointment)."""
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    a = book_today(client, w, (w["pat"], w["profile"]), slot, minutes, db)
    status(client, w["rec"], a["id"], "checked_in")
    status(client, w["dhead"], a["id"], "in_consultation")
    return w, a


def url(a, tail=""):
    return f"{API}/appointments/{a['id']}/consultation{tail}"


def start(client, w, a, expect=200):
    r = client.post(url(a), headers=w["dhead"])
    assert r.status_code == expect, r.text
    return r.json()


def save(client, w, a, version, expect=200, **fields):
    r = client.put(url(a), headers=w["dhead"], json={"version": version, **fields})
    assert r.status_code == expect, r.text
    return r.json()


def htn(client, w):
    r = client.get(f"{API}/diagnoses", headers=w["dhead"], params={"q": DX})
    assert r.status_code == 200, r.text
    return r.json()[0]


def finalize(client, w, a, version, expect=200, **extra):
    r = client.post(url(a, "/finalize"), headers=w["dhead"], json={"version": version, **extra})
    assert r.status_code == expect, r.text
    return r.json()


def ready(client, w, a):
    """A saved consultation with a complaint and a primary diagnosis; returns it."""
    c = start(client, w, a)
    return save(
        client,
        w,
        a,
        c["version"],
        chief_complaint="Headache for three days",
        assessment="Tension type",
        plan="Rest and fluids",
        diagnoses=[{"diagnosis_id": htn(client, w)["id"], "is_primary": True}],
    )


# ---------------- consultation workflow ----------------


def test_start_is_idempotent_prefilled_and_needs_the_appointment_in_consultation(client, two_tenants, db):
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    a = book_today(client, w, (w["pat"], w["profile"]), slot, 5, db)
    assert start(client, w, a, 409) and True
    status(client, w["rec"], a["id"], "checked_in")
    status(client, w["dhead"], a["id"], "in_consultation")
    c = start(client, w, a)
    assert c["status"] == "draft" and c["version"] == 1 and c["editable"]
    assert c["chief_complaint"] == "Fever for two days"  # pre-filled from the booking reason
    assert start(client, w, a)["id"] == c["id"]
    assert len(c["revisions"]) == 1


def test_save_draft_resume_and_stale_versions_are_refused(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = start(client, w, a)
    c2 = save(client, w, a, 1, symptoms="Throbbing", symptom_duration="3 days", examination="BP normal")
    assert c2["status"] == "in_progress" and c2["version"] == 2 and c2["symptom_duration"] == "3 days"
    stale = save(client, w, a, 1, expect=409, plan="Overwrite")
    assert stale["error"]["code"] == "stale_version"
    got = client.get(url(a), headers=w["dhead"]).json()
    assert got["examination"] == "BP normal" and got["plan"] is None  # nothing from the stale save
    assert [r["kind"] for r in got["revisions"]] == ["save", "save"] and c["id"] == got["id"]
    # fields not sent are untouched; null clears
    c3 = save(client, w, a, 2, symptoms=None)
    assert c3["symptoms"] is None and c3["examination"] == "BP normal"


def test_diagnoses_catalogue_free_text_and_one_primary(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = start(client, w, a)
    hits = client.get(f"{API}/diagnoses", headers=w["dhead"], params={"q": "hypert"}).json()
    assert any(h["code"] == "I10" for h in hits)
    assert client.get(f"{API}/diagnoses", headers=w["dhead"], params={"q": ""}).json() == []
    d = htn(client, w)
    c = save(
        client,
        w,
        a,
        c["version"],
        diagnoses=[
            {"diagnosis_id": d["id"], "is_primary": True},
            {"label": "Stress related", "note": "work"},
        ],
    )
    assert [(x["code"], x["is_primary"]) for x in c["diagnoses"]] == [("I10", True), (None, False)]
    two = save(
        client,
        w,
        a,
        c["version"],
        expect=422,
        diagnoses=[{"label": "A one", "is_primary": True}, {"label": "B two", "is_primary": True}],
    )
    assert two["error"]["code"] == "validation_error"
    dup = save(
        client, w, a, c["version"], expect=422, diagnoses=[{"label": "Same one"}, {"label": "same ONE"}]
    )
    assert dup["error"]["code"] == "validation_error"
    both = client.put(
        url(a),
        headers=w["dhead"],
        json={"version": c["version"], "diagnoses": [{"diagnosis_id": d["id"], "label": "x1"}]},
    )
    assert both.status_code == 422
    assert (
        len(client.get(url(a), headers=w["dhead"]).json()["diagnoses"]) == 2
    )  # failed saves changed nothing


def test_finalize_needs_complaint_and_primary_diagnosis_then_completes_the_appointment(
    client, two_tenants, db
):
    w, a = in_room(client, two_tenants, db)
    c = start(client, w, a)
    c = save(client, w, a, c["version"], chief_complaint=None)
    miss = finalize(client, w, a, c["version"], 422)
    assert miss["error"]["code"] == "incomplete_consultation"
    assert set(miss["error"]["details"]["missing"]) == {"chief complaint", "at least one diagnosis"}
    c = save(
        client, w, a, c["version"], chief_complaint="Cough", diagnoses=[{"label": "Cough, cause unclear"}]
    )
    assert finalize(client, w, a, c["version"], 422)["error"]["details"]["missing"] == ["a primary diagnosis"]
    c = save(client, w, a, c["version"], diagnoses=[{"label": "Cough, cause unclear", "is_primary": True}])
    done = finalize(client, w, a, c["version"])
    assert (
        done["status"] == "finalized"
        and done["finalized_at"]
        and not done["editable"]
        and done["can_add_addendum"]
    )
    assert done["appointment_status"] == "completed"
    assert done["revisions"][-1]["kind"] == "finalize"


def test_finalize_without_completing_and_completion_guard(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = ready(client, w, a)
    # the appointment cannot be completed while its consultation is unfinished
    blocked = status(client, w["dhead"], a["id"], "completed", 409)
    assert blocked["error"]["code"] == "consultation_not_finalized"
    done = finalize(client, w, a, c["version"], complete_appointment=False)
    assert done["status"] == "finalized" and done["appointment_status"] == "in_consultation"
    assert status(client, w["dhead"], a["id"], "completed")["status"] == "completed"


def test_appointment_without_a_consultation_can_still_be_completed(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    assert status(client, w["dhead"], a["id"], "completed")["status"] == "completed"


def test_finalized_consultation_cannot_be_edited_only_addended(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = ready(client, w, a)
    done = finalize(client, w, a, c["version"])
    again = save(client, w, a, done["version"], expect=409, plan="Silent change")
    assert again["error"]["code"] == "consultation_finalized"
    assert finalize(client, w, a, done["version"], 409)["error"]["code"] == "consultation_finalized"
    r = client.post(
        url(a, "/addenda"),
        headers=w["dhead"],
        json={"reason": "Lab result came", "text": "Add: BP recheck normal"},
    )
    assert r.status_code == 201, r.text
    after = r.json()
    assert after["plan"] == "Rest and fluids" and after["version"] == done["version"]  # original untouched
    assert [x["text"] for x in after["addenda"]] == ["Add: BP recheck normal"] and after["addenda"][0][
        "author_name"
    ]
    assert [x["kind"] for x in after["revisions"]][-2:] == ["finalize", "addendum"]
    short = client.post(url(a, "/addenda"), headers=w["dhead"], json={"reason": "x", "text": "no"})
    assert short.status_code == 422
    n = db.execute(
        text(
            "select count(*) from audit_events where action in ('consultation.finalize','consultation.addendum')"
        )
    ).scalar()
    assert n == 2


def test_addendum_is_refused_before_finalization(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    r = client.post(
        url(a, "/addenda"), headers=w["dhead"], json={"reason": "Just because", "text": "Some text"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_finalized"


def test_database_refuses_changes_to_finalized_and_history_rows(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = ready(client, w, a)
    done = finalize(client, w, a, c["version"])
    for sql in (
        "update consultations set plan = 'x' where id = :i",
        "delete from consultations where id = :i",
        "insert into consultation_diagnoses (id, consultation_id, label, is_primary) values (gen_random_uuid(), :i, 'late', false)",
        "delete from consultation_diagnoses where consultation_id = :i",
        "update consultation_revisions set kind = 'x' where consultation_id = :i",
        "delete from consultation_revisions where consultation_id = :i",
    ):
        with pytest.raises(DBAPIError):
            db.execute(text(sql), {"i": done["id"]})
        db.rollback()


def test_only_the_treating_doctor_can_document(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    _, other = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    assert client.get(url(a), headers=other).status_code == 404
    assert client.post(url(a), headers=other).status_code == 404
    for who in (w["rec"], w["admin"], w["pat"], two_tenants["b"]["admin"]):
        assert client.get(url(a), headers=who).status_code == 403
        assert client.post(url(a), headers=who).status_code == 403
        assert client.put(url(a), headers=who, json={"version": 1}).status_code == 403
        assert client.get(f"{API}/diagnoses", headers=who, params={"q": "I10"}).status_code == 403
    for p in (Perm := __import__("app.core.permissions", fromlist=["x"])).ROLE_PERMISSIONS[
        Perm.Role.RECEPTIONIST
    ]:
        assert p != Perm.Perm.CLINICAL_WRITE


def test_consultation_reads_are_audited(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    client.get(url(a), headers=w["dhead"])
    n = db.execute(text("select count(*) from audit_events where action = 'consultation.view'")).scalar()
    assert n == 1


# ---------------- vitals ----------------


def vit(client, w, a, expect=201, **body):
    r = client.post(f"{API}/appointments/{a['id']}/vitals", headers=w["dhead"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def test_vitals_convert_units_compute_bmi_and_keep_what_was_entered(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    v = vit(
        client,
        w,
        a,
        bp_systolic=128,
        bp_diastolic=82,
        pulse=76,
        temperature=100.4,
        temperature_unit="F",
        height=70,
        height_unit="in",
        weight=176,
        weight_unit="lb",
        spo2=98,
        respiratory_rate=16,
    )
    assert v["temperature_c"] == 38.0 and v["height_cm"] == 177.8 and v["weight_kg"] == 79.8
    assert v["bmi"] == 25.2 and v["source"] == "clinician" and v["recorded_by_name"] and v["measured_at"]
    assert v["entered"]["temperature"] == {"value": 100.4, "unit": "F"} and v["units"]["bp"] == "mmHg"
    metric = vit(client, w, a, height=170, weight=68.5, source="device")
    assert metric["bmi"] == 23.7 and metric["source"] == "device"
    assert vit(client, w, a, weight=70)["bmi"] is None  # no height in this record: no guess


def test_vitals_validation(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    for bad in (
        {},
        {"bp_systolic": 120},
        {"bp_systolic": 80, "bp_diastolic": 90},
        {"temperature": 120},
        {"temperature": 50, "temperature_unit": "F"},
        {"pulse": 5},
        {"spo2": 120},
        {"height": 500},
        {"weight": 0.2},
        {"pulse": 70, "measured_at": "2999-01-01T00:00:00Z"},
    ):
        assert (
            client.post(f"{API}/appointments/{a['id']}/vitals", headers=w["dhead"], json=bad).status_code
            == 422
        ), bad


def test_vitals_need_arrival_are_append_only_and_audited(client, two_tenants, db):
    w = world(client, two_tenants)
    slot = free_slots(client, w["pat"], w)[0]
    a = book_today(client, w, (w["pat"], w["profile"]), slot, 5, db)
    assert vit(client, w, a, 409, pulse=70)["error"]["code"] == "vitals_unavailable"
    status(client, w["rec"], a["id"], "checked_in")
    v = vit(client, w, a, pulse=70)
    with pytest.raises(DBAPIError):
        db.execute(text("update vitals set pulse = 1 where id = :i"), {"i": v["id"]})
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("delete from vitals where id = :i"), {"i": v["id"]})
    db.rollback()
    assert db.execute(text("select count(*) from audit_events where action = 'vitals.record'")).scalar() == 1
    assert (
        client.post(f"{API}/appointments/{a['id']}/vitals", headers=w["rec"], json={"pulse": 70}).status_code
        == 403
    )


def test_vitals_link_to_the_consultation_and_list_newest_first(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    first = vit(client, w, a, pulse=70, measured_at="2026-12-15T08:00:00Z")
    c = start(client, w, a)
    second = vit(client, w, a, pulse=80)
    assert first["consultation_id"] is None and second["consultation_id"] == c["id"]
    rows = client.get(f"{API}/appointments/{a['id']}/vitals", headers=w["dhead"]).json()
    assert [r["pulse"] for r in rows] == [80, 70]
    assert client.get(f"{API}/appointments/{a['id']}/vitals", headers=w["rec"]).status_code == 403


# ---------------- allergies, conditions, medications ----------------


def item(client, w, a, kind, name, expect=201, **kw):
    r = client.post(
        f"{API}/appointments/{a['id']}/clinical-items",
        headers=w["dhead"],
        json={"kind": kind, "name": name, **kw},
    )
    assert r.status_code == expect, r.text
    return r.json()


def test_clinical_items_lifecycle_and_duplicates(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    al = item(client, w, a, "allergy", "Penicillin", detail="Rash, moderate")
    item(client, w, a, "condition", "Hypertension")
    item(client, w, a, "medication", "Amlodipine 5 mg", detail="Once daily")
    assert item(client, w, a, "allergy", "penicillin", 409)["error"]["code"] == "duplicate"
    assert (
        client.post(
            f"{API}/appointments/{a['id']}/clinical-items",
            headers=w["dhead"],
            json={"kind": "other", "name": "xx"},
        ).status_code
        == 422
    )
    listed = client.get(f"{API}/appointments/{a['id']}/clinical-items", headers=w["dhead"]).json()
    assert {(i["kind"], i["name"]) for i in listed} == {
        ("allergy", "Penicillin"),
        ("condition", "Hypertension"),
        ("medication", "Amlodipine 5 mg"),
    }
    r = client.post(
        f"{API}/appointments/{a['id']}/clinical-items/{al['id']}/resolve",
        headers=w["dhead"],
        json={"status": "entered_in_error", "resolution": "Recorded for the wrong patient"},
    )
    assert r.status_code == 200 and r.json()["status"] == "entered_in_error" and r.json()["resolved_at"]
    again = client.post(
        f"{API}/appointments/{a['id']}/clinical-items/{al['id']}/resolve",
        headers=w["dhead"],
        json={"resolution": "second time"},
    )
    assert again.status_code == 409
    active = client.get(f"{API}/appointments/{a['id']}/clinical-items", headers=w["dhead"]).json()
    assert "Penicillin" not in [i["name"] for i in active]
    allr = client.get(
        f"{API}/appointments/{a['id']}/clinical-items", headers=w["dhead"], params={"include_inactive": True}
    ).json()
    assert "Penicillin" in [i["name"] for i in allr]
    assert (
        item(client, w, a, "allergy", "Penicillin")["status"] == "active"
    )  # a corrected entry can be re-added
    assert client.get(f"{API}/appointments/{a['id']}/clinical-items", headers=w["rec"]).status_code == 403
    assert (
        client.post(
            f"{API}/appointments/{a['id']}/clinical-items",
            headers=w["rec"],
            json={"kind": "allergy", "name": "Dust"},
        ).status_code
        == 403
    )


def test_medication_review_is_recorded_on_the_consultation(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = start(client, w, a)
    c = save(client, w, a, c["version"], medications_reviewed=True)
    assert c["medications_reviewed_at"]
    assert save(client, w, a, c["version"], medications_reviewed=False)["medications_reviewed_at"] is None


# ---------------- chart integration ----------------


def test_finalized_work_appears_in_the_chart_with_source_and_author(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    item(client, w, a, "allergy", "Penicillin", detail="Rash")
    item(client, w, a, "condition", "Asthma")
    item(client, w, a, "medication", "Salbutamol inhaler")
    vit(client, w, a, bp_systolic=120, bp_diastolic=80, pulse=72)
    draft = ready(client, w, a)
    c = chart(client, w["dhead"], a["id"])
    sec = {s["key"]: s for s in c["sections"]}
    assert sec["consultations"]["entries"] == []  # drafts are not part of the record yet
    finalize(client, w, a, draft["version"], complete_appointment=False)
    c = chart(client, w["dhead"], a["id"])
    sec = {s["key"]: s for s in c["sections"]}
    cons = sec["consultations"]["entries"][0]
    assert (
        cons["title"].startswith("Consultation: Essential (primary) hypertension") and cons["author"]["name"]
    )
    assert cons["source"]["clinic_id"] == w["c1"] and cons["source"]["organisation"]
    assert [e["title"] for e in sec["allergies"]["entries"]] == ["Penicillin"]
    assert (
        sec["allergies"]["entries"][0]["summary"] == "Rash"
        and sec["conditions"]["entries"][0]["title"] == "Asthma"
    )
    assert sec["medications"]["entries"][0]["title"] == "Salbutamol inhaler"
    assert "BP 120/80 mmHg" in sec["vitals"]["entries"][0]["summary"]
    assert all(
        sec[k]["available"] for k in ("consultations", "allergies", "conditions", "medications", "vitals")
    )
    assert sec["prescriptions"]["available"] and sec["reports"]["available"]
    alert = next(x for x in c["alerts"] if x["kind"] == "allergy" and x["source"]["type"] == "clinic")
    assert "Penicillin" in alert["text"]


def test_clinical_records_of_other_clinics_follow_the_consent_rule(client, two_tenants, db):
    from tests.test_doctor_workspace import visit_elsewhere

    w, a = in_room(client, two_tenants, db)
    elsewhere, cb = visit_elsewhere(client, two_tenants, db, w)
    db.execute(
        text(
            "insert into vitals (id, tenant_id, clinic_id, patient_id, recorded_by, measured_at, source, pulse, entered) "
            "select gen_random_uuid(), c.tenant_id, c.id, :p, u.id, now() - interval '3 days', 'clinician', 64, '{}' "
            "from clinics c, users u where c.id = :c and u.id = (select id from users where tenant_id = c.tenant_id limit 1)"
        ),
        {"p": w["profile"]["id"], "c": cb},
    )
    db.commit()
    pid = w["profile"]["id"]
    vitals_url = f"{API}/appointments/{a['id']}/vitals"
    assert client.get(vitals_url, headers=w["dhead"]).json() == []
    client.post(
        f"{API}/me/patients/{pid}/consents",
        headers=w["pat"],
        json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
    )
    rows = client.get(vitals_url, headers=w["dhead"]).json()
    assert [(r["pulse"], r["via_consent"]) for r in rows] == [(64, True)]
    assert elsewhere
