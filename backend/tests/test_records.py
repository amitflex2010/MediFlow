import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import register_patient
from tests.test_appointments import API
from tests.test_consultations import finalize, in_room, item, ready
from tests.test_doctor_workspace import chart, visit_elsewhere
from tests.test_labs import PDF, PNG, upload


def share(client, w, expect=201, **body):
    body = {"clinic_id": w["c1"], "purpose": "Second opinion", **body}
    url = f"{API}/me/patients/{w['profile']['id']}/consents"
    r = client.post(url, headers=w["pat"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def timeline(client, w, appt=None, headers=None, **params):
    url = (
        f"{API}/appointments/{appt['id']}/timeline"
        if appt
        else f"{API}/me/patients/{w['profile']['id']}/timeline"
    )
    r = client.get(url, headers=headers or (w["dhead"] if appt else w["pat"]), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def document(client, w, expect=201, clinic=None, **data):
    url = f"{API}/me/patients/{w['profile']['id']}/reports"
    form = {"clinic_id": clinic or w["c1"], "category": "imaging", "title": "Old scan", **data}
    return upload(client, url, w["pat"], expect, **form)


def far_records(client, two_tenants, db, w):
    """A visit, a condition, an allergy and a patient document held by another organisation's clinic."""
    appt, cb = visit_elsewhere(client, two_tenants, db, w)
    for kind, name in (("condition", "Far condition"), ("allergy", "Penicillin")):
        db.execute(
            text(
                "insert into clinical_items (tenant_id, clinic_id, patient_id, kind, name, recorded_by) "
                "select c.tenant_id, c.id, :p, :k, :n, (select id from users limit 1) "
                "from clinics c where c.id = :c"
            ),
            {"p": w["profile"]["id"], "k": kind, "n": name, "c": cb},
        )
    db.commit()
    doc = document(client, w, clinic=cb, title="Far document", report_date="2026-01-15")
    return cb, doc


def titles(data):
    return {e["title"] for e in data["entries"]}


# ---------------- sharing ----------------


def test_sharing_needs_a_purpose_and_always_includes_allergies(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    url = f"{API}/me/patients/{w['profile']['id']}/consents"
    assert client.post(url, headers=w["pat"], json={"clinic_id": w["c1"]}).status_code == 422
    share(client, w, 422, record_types=[])
    share(client, w, 422, record_types=["secrets"])
    c = share(client, w, record_types=["conditions"])
    assert c["purpose"] == "Second opinion" and c["record_types"] == ["allergies", "conditions"]
    assert share(client, w)["record_types"] is None


def test_only_shared_types_reach_the_other_clinic(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    cb, doc = far_records(client, two_tenants, db, w)
    file_url = f"{API}/reports/{doc['id']}/file"
    assert titles(timeline(client, w, a)) == set()

    share(client, w, record_types=["conditions"])
    seen = timeline(client, w, a)
    assert titles(seen) == {"Far condition", "Penicillin"}
    assert all(e["via_consent"] for e in seen["entries"])
    assert "documents" in seen["not_shared"] and "allergies" not in seen["not_shared"]
    assert client.get(file_url, headers=w["dhead"]).status_code == 404
    assert client.get(f"{API}/appointments/{a['id']}/reports", headers=w["dhead"]).json() == []
    items = client.get(f"{API}/appointments/{a['id']}/clinical-items", headers=w["dhead"]).json()
    assert {i["name"] for i in items} == {"Far condition", "Penicillin"}
    sections = {s["key"]: s for s in chart(client, w["dhead"], a["id"])["sections"]}
    assert sections["documents"]["entries"] == [] and "Not shared" in sections["documents"]["note"]
    assert sections["conditions"]["note"] is None

    share(client, w, record_types=["documents"])  # replaces the earlier grant
    seen = timeline(client, w, a)
    assert titles(seen) == {"Far document (2026-01-15)", "Penicillin"}
    assert client.get(file_url, headers=w["dhead"]).content == PDF
    items = client.get(f"{API}/appointments/{a['id']}/clinical-items", headers=w["dhead"]).json()
    assert [i["name"] for i in items] == ["Penicillin"]


def test_revoked_and_expired_shares_stop_at_once(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    far_records(client, two_tenants, db, w)
    c = share(client, w)
    assert "Far condition" in titles(timeline(client, w, a))
    db.execute(
        text(
            "update record_consents set created_at = now() - interval '2 days', "
            "expires_at = now() - interval '1 day'"
        )
    )
    db.commit()
    assert titles(timeline(client, w, a)) == set()
    c = share(client, w)
    client.delete(f"{API}/me/patients/{w['profile']['id']}/consents/{c['id']}", headers=w["pat"])
    assert titles(timeline(client, w, a)) == set()


# ---------------- timeline ----------------


def test_timeline_is_chronological_sourced_filtered_and_linked(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = ready(client, w, a)
    finalize(client, w, a, c["version"])
    item(client, w, a, "procedure", "Appendectomy", detail="2019")
    item(client, w, a, "vaccination", "Tetanus booster")
    document(client, w, report_date="2020-03-04", description="From my old hospital")
    mine = timeline(client, w)
    dates = [e["occurred_at"] for e in mine["entries"]]
    assert dates == sorted(dates, reverse=True) and mine["total"] == len(dates)
    by_kind = {e["kind"]: e for e in mine["entries"]}
    assert {"consultation", "procedure", "vaccination", "document"} <= set(by_kind)
    for e in mine["entries"]:
        assert e["source"]["label"] and e["author"]["name"]
    assert by_kind["consultation"]["appointment_id"] == a["id"]
    # the doctor's assessment and plan are not shown to the patient
    assert "Assessment" not in by_kind["consultation"]["details"]
    assert "Tension type" not in str(by_kind["consultation"])
    doctors = timeline(client, w, a)
    assert "Plan" in next(e for e in doctors["entries"] if e["kind"] == "consultation")["details"]

    assert [e["kind"] for e in timeline(client, w, type="documents")["entries"]] == ["document"]
    old = timeline(client, w, date_from="2020-03-04", date_to="2020-03-04")
    assert [e["kind"] for e in old["entries"]] == ["document"]
    assert timeline(client, w, date_to="2020-03-03")["entries"] == []
    doctor_id = doctors["doctors"][0]["id"]
    assert {e["author"]["user_id"] for e in timeline(client, w, doctor_id=doctor_id)["entries"]} == {
        doctor_id
    }
    assert timeline(client, w, clinic_id=two_tenants["b"]["clinic"]["id"])["entries"] == []
    assert [c["id"] for c in mine["clinics"]] == [w["c1"]]


def test_closed_entries_stay_in_history_but_leave_the_chart(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    m = item(client, w, a, "medication", "Amlodipine")
    client.post(
        f"{API}/appointments/{a['id']}/clinical-items/{m['id']}/resolve",
        headers=w["dhead"],
        json={"status": "resolved", "resolution": "Course finished"},
    )
    entry = timeline(client, w, a, type="medications")["entries"][0]
    assert entry["current"] is False and entry["details"]["Closed"] == "Course finished"
    sections = {s["key"]: s for s in chart(client, w["dhead"], a["id"])["sections"]}
    assert sections["medications"]["entries"] == []


def test_timeline_is_private(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    mine = f"{API}/me/patients/{w['profile']['id']}/timeline"
    doctors = f"{API}/appointments/{a['id']}/timeline"
    assert client.get(mine, headers=stranger).status_code == 404
    for who in (w["rec"], w["admin"], w["pat"], stranger):
        assert client.get(doctors, headers=who).status_code == 403
    assert client.get(mine, headers=w["dhead"]).status_code == 403


# ---------------- patient documents ----------------


def test_patient_corrects_and_withdraws_a_document(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    d = document(client, w, content=PNG, name="scan.png", ctype="image/png")
    assert d["source"] == "patient" and d["category"] == "imaging"
    url = f"{API}/me/documents/{d['id']}"
    change = {"title": "Knee X-ray", "report_date": "2025-05-05", "category": "surgery"}
    out = client.patch(url, headers=w["pat"], json={**change, "description": "Before surgery"})
    assert out.status_code == 200 and out.json()["title"] == "Knee X-ray"
    history = client.get(f"{url}/history", headers=w["pat"]).json()
    assert history[0]["previous"]["title"] == "Old scan" and history[0]["previous"]["category"] == "imaging"
    future = {**change, "report_date": "2999-01-01"}
    assert client.patch(url, headers=w["pat"], json=future).status_code == 422

    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    assert client.patch(url, headers=stranger, json=change).status_code == 404
    assert client.post(f"{url}/withdraw", headers=stranger).status_code == 404
    assert client.patch(url, headers=w["dhead"], json=change).status_code == 403

    for sql in (
        "update reports set storage_key = 'x' where id = :i",
        "update reports set source = 'clinic' where id = :i",
        "delete from reports where id = :i",
    ):
        with pytest.raises(DBAPIError):
            db.execute(text(sql), {"i": d["id"]})
        db.rollback()

    assert client.post(f"{url}/withdraw", headers=w["pat"]).status_code == 204
    for who, path in (
        (w["dhead"], f"/reports/{d['id']}/file"),
        (w["dhead"], f"/reports/{d['id']}"),
        (w["pat"], f"/me/reports/{d['id']}/file"),
    ):
        assert client.get(f"{API}{path}", headers=who).status_code == 404
    assert client.get(f"{API}/appointments/{a['id']}/reports", headers=w["dhead"]).json() == []
    assert client.get(f"{API}/doctor/reports", headers=w["dhead"]).json() == []
    assert timeline(client, w)["entries"] == []
    assert client.patch(url, headers=w["pat"], json=change).status_code == 404
    assert db.execute(text("select count(*) from reports")).scalar() == 1  # kept
    document(client, w, content=PNG, name="scan.png", ctype="image/png")  # may be uploaded again


def test_staff_uploads_are_not_patient_documents(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    pid = w["profile"]["id"]
    desk = f"{API}/clinics/{w['c1']}/patients/{pid}/reports"
    upload(client, desk, w["rec"], 422, source="patient")
    upload(client, f"{API}/appointments/{a['id']}/reports", w["dhead"], 422, source="patient")
    ack = upload(client, desk, w["rec"])
    change = {"title": "Changed", "report_date": "2025-05-05", "category": "other"}
    assert client.patch(f"{API}/me/documents/{ack['id']}", headers=w["pat"], json=change).status_code == 404
    with pytest.raises(DBAPIError):
        db.execute(text("update reports set title = 'x' where id = :i"), {"i": ack["id"]})
    db.rollback()


# ---------------- access history ----------------


def test_patient_sees_who_opened_their_records(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    d = document(client, w)
    url = f"{API}/me/patients/{w['profile']['id']}/access-history"
    assert client.get(url, headers=w["pat"]).json() == []  # own actions are not listed
    chart(client, w["dhead"], a["id"])
    timeline(client, w, a)
    client.get(f"{API}/reports/{d['id']}/file", headers=w["dhead"])
    client.get(f"{API}/appointments/{a['id']}/vitals", headers=w["dhead"])
    client.get(f"{API}/me/reports/{d['id']}/file", headers=w["pat"])
    rows = client.get(url, headers=w["pat"]).json()
    assert [r["action"] for r in rows] == [
        "Viewed clinical entries",
        "Opened a report file",
        "Opened the timeline",
        "Opened the patient chart",
    ]
    assert all(r["who"] and r["clinic"] for r in rows)
    assert set(rows[0]) == {"at", "who", "clinic", "action"}
    stranger, other = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    assert client.get(url, headers=stranger).status_code == 404
    theirs = f"{API}/me/patients/{other['id']}/access-history"
    assert client.get(theirs, headers=stranger).json() == []
    assert client.get(url, headers=w["dhead"]).status_code == 403
