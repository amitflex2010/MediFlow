import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import make_doctor, register_patient
from tests.test_appointments import API
from tests.test_consultations import in_room, start
from tests.test_doctor_workspace import SECOND, chart, visit_elsewhere

PDF = b"%PDF-1.4\n% test report\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def catalogue_item(client, headers, name):
    r = client.get(f"{API}/lab-tests", headers=headers, params={"q": name})
    assert r.status_code == 200, r.text
    return next(t for t in r.json() if t["name"] == name)


def order(client, w, a, expect=201, **body):
    r = client.post(f"{API}/appointments/{a['id']}/lab-orders", headers=w["dhead"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def upload(client, url, headers, expect=201, content=PDF, name="cbc.pdf", ctype="application/pdf", **data):
    form = {"title": "Complete blood count", "report_date": "2026-12-01", "source": "external_lab", **data}
    r = client.post(url, headers=headers, data=form, files={"file": (name, content, ctype)})
    assert r.status_code == expect, r.text
    return r.json()


def doctor_upload(client, w, a, expect=201, **kw):
    return upload(client, f"{API}/appointments/{a['id']}/reports", w["dhead"], expect, **kw)


def ordered(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    o = order(client, w, a, test_ids=[catalogue_item(client, w["dhead"], "Complete blood count")["id"]])
    return w, a, o


# ---------------- catalogue ----------------


def test_catalogue_search_and_organisation_tests_with_ranges(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    cbc = catalogue_item(client, w["dhead"], "Complete blood count")
    assert cbc["scope"] == "platform" and [p["unit"] for p in cbc["parameters"]][0] == "g/dL"
    assert all(p["ref_low"] is None and p["ref_high"] is None for p in cbc["parameters"])  # none assumed
    body = {
        "name": "Vitamin D",
        "category": "Biochemistry",
        "sample_type": "Blood",
        "parameters": [{"name": "25-OH vitamin D", "unit": "ng/mL", "ref_low": 30, "ref_high": 100}],
    }
    made = client.post(f"{API}/lab-tests", headers=w["admin"], json=body)
    assert made.status_code == 201 and made.json()["scope"] == "clinic"
    assert client.post(f"{API}/lab-tests", headers=w["admin"], json=body).status_code == 409
    bad = {**body, "name": "Odd", "parameters": [{"name": "x", "ref_low": 5, "ref_high": 1}]}
    assert client.post(f"{API}/lab-tests", headers=w["admin"], json=bad).status_code == 422
    for who in (w["dhead"], w["rec"], w["pat"]):
        assert client.post(f"{API}/lab-tests", headers=who, json=body).status_code == 403
    other = two_tenants["b"]["admin"]
    assert client.get(f"{API}/lab-tests", headers=other, params={"q": "Vitamin"}).json() == []
    assert (
        client.patch(f"{API}/lab-tests/{cbc['id']}", headers=w["admin"], json={"active": False}).status_code
        == 404
    )
    off = client.patch(f"{API}/lab-tests/{made.json()['id']}", headers=w["admin"], json={"active": False})
    assert off.json()["active"] is False
    assert client.get(f"{API}/lab-tests", headers=w["dhead"], params={"q": "Vitamin"}).json() == []


# ---------------- orders ----------------


def test_doctor_orders_tests_from_a_consultation(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    cbc = catalogue_item(client, w["dhead"], "Complete blood count")["id"]
    assert order(client, w, a, 409, test_ids=[cbc])["error"]["code"] == "no_consultation"
    c = start(client, w, a)
    o = order(
        client,
        w,
        a,
        test_ids=[cbc],
        custom=[{"name": "Special serology"}],
        notes="Fasting",
        external_provider="City Labs",
    )
    assert (
        o["reference"].startswith("LAB-") and o["status"] == "requested" and o["consultation_id"] == c["id"]
    )
    assert [i["name"] for i in o["items"]] == ["Complete blood count", "Special serology"]
    assert o["clinic_id"] == w["c1"] and o["doctor_name"] and o["external_provider"] == "City Labs"
    assert o["next_statuses"] == ["collected", "processing", "completed", "cancelled"]
    assert order(client, w, a, 422)["error"]["code"] == "validation_error"
    order(client, w, a, 422, custom=[{"name": "Dup"}, {"name": "dup"}])
    order(client, w, a, 422, test_ids=["00000000-0000-0000-0000-000000000009"])


def test_order_status_flow_history_and_cancel_reason(client, two_tenants, db):
    w, a, o = ordered(client, two_tenants, db)
    url = f"{API}/lab-orders/{o['id']}/status"

    def move(status, expect=200, **kw):
        r = client.post(url, headers=w["dhead"], json={"status": status, **kw})
        assert r.status_code == expect, r.text
        return r.json()

    move("collected", external_reference="S-100")
    done = move("processing")
    assert done["external_reference"] == "S-100"
    assert move("requested", 409)["error"]["code"] == "invalid_transition"
    assert move("cancelled", 422)["error"]["code"] == "reason_required"
    done = move("completed")
    assert [h["status"] for h in done["history"]] == ["requested", "collected", "processing", "completed"]
    assert move("cancelled", 409, note="too late")["error"]["code"] == "invalid_transition"
    for sql in ("update lab_order_events set status = 'x'", "delete from lab_order_events"):
        with pytest.raises(DBAPIError):
            db.execute(text(sql))
        db.rollback()


def test_only_the_treating_doctor_manages_orders(client, two_tenants, db):
    w, a, o = ordered(client, two_tenants, db)
    _, other = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    url = f"{API}/lab-orders/{o['id']}/status"
    assert client.post(url, headers=other, json={"status": "collected"}).status_code == 404
    assert client.get(f"{API}/appointments/{a['id']}/lab-orders", headers=other).status_code == 404
    for who in (w["rec"], w["admin"], w["pat"], two_tenants["b"]["admin"]):
        assert client.get(f"{API}/appointments/{a['id']}/lab-orders", headers=who).status_code == 403
        assert client.post(url, headers=who, json={"status": "collected"}).status_code == 403
    mine = client.get(f"{API}/me/patients/{w['profile']['id']}/lab-orders", headers=w["pat"]).json()
    assert mine[0]["reference"] == o["reference"] and mine[0]["tests"] == ["Complete blood count"]


# ---------------- report files ----------------


def test_upload_links_report_to_patient_and_order_and_serves_the_original(client, two_tenants, db):
    w, a, o = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a, order_id=o["id"], lab_name="City Labs")
    assert r["patient_id"] == w["profile"]["id"] and r["order_reference"] == o["reference"]
    assert r["content_type"] == "application/pdf" and r["size_bytes"] == len(PDF) and r["reviewed"] is False
    assert "storage_key" not in r and "sha256" not in r
    got = client.get(f"{API}/reports/{r['id']}/file", headers=w["dhead"])
    assert got.status_code == 200 and got.content == PDF
    assert (
        got.headers["content-disposition"].startswith("inline") and "no-store" in got.headers["cache-control"]
    )
    assert (
        got.headers["x-content-type-options"] == "nosniff"
        and got.headers["content-security-policy"] == "sandbox"
    )
    dl = client.get(f"{API}/reports/{r['id']}/file", headers=w["dhead"], params={"download": True})
    assert dl.headers["content-disposition"].startswith("attachment")
    orders = client.get(f"{API}/appointments/{a['id']}/lab-orders", headers=w["dhead"]).json()
    assert orders[0]["report_count"] == 1
    n = db.execute(text("select count(*) from audit_events where action = 'report.download'")).scalar()
    assert n == 2


def test_upload_validation(client, two_tenants, db):
    w, a, o = ordered(client, two_tenants, db)
    bad = doctor_upload(client, w, a, 415, content=b"<html><script>alert(1)</script>", name="x.pdf")
    assert bad["error"]["code"] == "unsupported_file_type"  # the content decides, not the claimed type
    doctor_upload(client, w, a, 422, content=b"")
    doctor_upload(client, w, a, 413, content=b"%PDF-" + b"0" * (5 * 1024 * 1024 + 1))
    doctor_upload(client, w, a, 422, report_date="2999-01-01")
    doctor_upload(client, w, a, 422, title="x")
    doctor_upload(client, w, a, 404, order_id="00000000-0000-0000-0000-000000000009")
    img = doctor_upload(client, w, a, content=PNG, name="scan.png", ctype="image/png", title="Scan")
    assert img["content_type"] == "image/png"
    dup = doctor_upload(client, w, a, 409, content=PNG, name="again.png", title="Scan again")
    assert dup["error"]["code"] == "duplicate_report"


def test_files_cannot_be_fetched_by_guessing_identifiers(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a)
    url = f"{API}/reports/{r['id']}/file"
    _, other = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    assert client.get(url).status_code == 401
    assert client.get(url, headers=other).status_code == 404  # a doctor not treating this patient
    assert client.get(f"{API}/reports/{r['id']}", headers=other).status_code == 404
    for who in (w["rec"], w["admin"], w["pat"], two_tenants["b"]["admin"], stranger):
        assert client.get(url, headers=who).status_code == 403
        assert client.get(f"{API}/reports/{r['id']}", headers=who).status_code == 403
    assert client.get(f"{API}/me/reports/{r['id']}/file", headers=stranger).status_code == 404
    assert client.get(f"{API}/me/reports/{r['id']}/file", headers=w["dhead"]).status_code == 403
    assert (
        client.get(f"{API}/reports/00000000-0000-0000-0000-000000000009/file", headers=w["dhead"]).status_code
        == 404
    )
    assert client.get(f"/storage/{r['id']}").status_code == 404  # files are not served statically


def test_front_desk_can_upload_but_not_read(client, two_tenants, db):
    w, _, _ = ordered(client, two_tenants, db)
    pid = w["profile"]["id"]
    url = f"{API}/clinics/{w['c1']}/patients/{pid}/reports"
    ack = upload(client, url, w["rec"])
    assert set(ack) == {"id", "title", "report_date"}
    assert client.get(f"{API}/reports/{ack['id']}/file", headers=w["rec"]).status_code == 403
    assert client.get(f"{API}/reports/{ack['id']}", headers=w["rec"]).status_code == 403
    assert client.get(f"{API}/doctor/reports", headers=w["rec"]).status_code == 403
    other_clinic = two_tenants["b"]["clinic"]["id"]
    upload(client, f"{API}/clinics/{other_clinic}/patients/{pid}/reports", w["rec"], 403)
    upload(
        client,
        f"{API}/clinics/{w['c1']}/patients/00000000-0000-0000-0000-000000000009/reports",
        w["rec"],
        404,
    )
    upload(client, url, w["pat"], 403)


def test_patient_uploads_and_reads_only_their_own(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    pid = w["profile"]["id"]
    url = f"{API}/me/patients/{pid}/reports"
    clinics = client.get(f"{API}/me/patients/{pid}/clinics", headers=w["pat"]).json()
    assert [c["id"] for c in clinics] == [w["c1"]]
    mine = upload(client, url, w["pat"], clinic_id=w["c1"], source="clinic", title="Old scan")
    assert mine["source"] == "patient" and mine["reviews"] == []
    assert client.get(f"{API}/me/reports/{mine['id']}/file", headers=w["pat"]).content == PDF
    elsewhere = two_tenants["b"]["clinic"]["id"]
    upload(client, url, w["pat"], 404, clinic_id=elsewhere, content=PNG)
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    upload(client, url, stranger, 404, clinic_id=w["c1"], content=PNG)
    assert client.get(url, headers=stranger).status_code == 404
    assert client.get(f"{API}/me/patients/{pid}/clinics", headers=stranger).status_code == 404
    # the treating doctor sees the patient's upload and it is waiting for review
    seen = client.get(f"{API}/appointments/{a['id']}/reports", headers=w["dhead"]).json()
    assert [x["id"] for x in seen] == [mine["id"]]
    assert [x["id"] for x in client.get(f"{API}/doctor/reports", headers=w["dhead"]).json()] == [mine["id"]]


# ---------------- structured results, review, corrections ----------------


def test_results_keep_units_ranges_source_and_flags(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a)
    hb = catalogue_item(client, w["dhead"], "Complete blood count")["parameters"][0]
    out = client.post(
        f"{API}/reports/{r['id']}/results",
        headers=w["dhead"],
        json={
            "results": [
                {"parameter_id": hb["id"], "value": "10.2", "ref_low": 12, "ref_high": 15.5},
                {"name": "Platelets", "value": "2.5", "unit": "lakh/µL", "ref_low": 1.5, "ref_high": 4.5},
                {"name": "WBC", "value": "12,500", "unit": "cells/µL", "ref_high": 11000},
                {"name": "Culture", "value": "Growth seen", "flag": "abnormal"},
                {"name": "No range", "value": "7"},
            ]
        },
    )
    assert out.status_code == 201, out.text
    res = {x["name"]: x for x in out.json()["results"]}
    assert res["Haemoglobin"]["unit"] == "g/dL" and res["Haemoglobin"]["flag"] == "low"
    assert res["Haemoglobin"]["flag_source"] == "rule" and res["Haemoglobin"]["ref_high"] == 15.5
    assert (
        res["Platelets"]["flag"] == "normal"
        and res["WBC"]["flag"] == "high"
        and res["WBC"]["value"] == "12,500"
    )
    assert res["Culture"]["flag"] == "abnormal" and res["Culture"]["flag_source"] == "lab"
    assert res["No range"]["flag"] is None and res["No range"]["flag_source"] is None
    assert res["WBC"]["source"] == "external_lab" and res["WBC"]["result_date"] == "2026-12-01"
    # the original file is untouched
    assert client.get(f"{API}/reports/{r['id']}/file", headers=w["dhead"]).content == PDF


def test_results_are_voided_not_edited_and_files_are_protected(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a)
    out = client.post(
        f"{API}/reports/{r['id']}/results",
        headers=w["dhead"],
        json={"results": [{"name": "Hb", "value": "9"}]},
    ).json()
    rid = out["results"][0]["id"]
    for sql, key in (
        ("update report_results set value = '15' where id = :i", rid),
        ("delete from report_results where id = :i", rid),
        ("update reports set storage_key = 'x' where id = :i", r["id"]),
        ("update reports set patient_id = patient_id, title = 'x' where id = :i", r["id"]),
        ("delete from reports where id = :i", r["id"]),
    ):
        with pytest.raises(DBAPIError):
            db.execute(text(sql), {"i": key})
        db.rollback()
    url = f"{API}/results/{rid}/void"
    assert client.post(url, headers=w["rec"], json={"reason": "typo"}).status_code == 403
    gone = client.post(url, headers=w["dhead"], json={"reason": "Typed wrong value"}).json()
    assert gone["results"][0]["voided"] and gone["results"][0]["value"] == "9"
    assert client.post(url, headers=w["dhead"], json={"reason": "again"}).status_code == 409
    mine = client.get(f"{API}/me/patients/{w['profile']['id']}/reports", headers=w["pat"]).json()
    assert mine[0]["results"] == []  # voided values are not shown to the patient


def test_review_adds_a_note_and_links_a_follow_up(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a)
    c = client.get(f"{API}/appointments/{a['id']}/consultation", headers=w["dhead"]).json()
    url = f"{API}/reports/{r['id']}/reviews"
    assert [x["id"] for x in client.get(f"{API}/doctor/reports", headers=w["dhead"]).json()] == [r["id"]]
    bad = client.post(
        url,
        headers=w["dhead"],
        json={"note": "see visit", "follow_up_consultation_id": "00000000-0000-0000-0000-000000000009"},
    )
    assert bad.status_code == 422
    ok = client.post(
        url,
        headers=w["dhead"],
        json={"note": "Mild anaemia, iron advised", "follow_up_consultation_id": c["id"]},
    )
    assert ok.status_code == 201 and ok.json()["reviewed"] is True
    assert (
        ok.json()["reviews"][0]["follow_up_consultation_id"] == c["id"]
        and ok.json()["reviews"][0]["doctor_name"]
    )
    assert client.get(f"{API}/doctor/reports", headers=w["dhead"]).json() == []
    everything = client.get(f"{API}/doctor/reports", headers=w["dhead"], params={"unreviewed": False}).json()
    assert len(everything) == 1
    mine = client.get(f"{API}/me/patients/{w['profile']['id']}/reports", headers=w["pat"]).json()
    assert mine[0]["reviewed"] is True and mine[0]["reviews"] == []  # notes stay with the doctors
    with pytest.raises(DBAPIError):
        db.execute(text("update report_reviews set note = 'x'"))
    db.rollback()


def test_entered_in_error_hides_from_patient_and_chart_but_keeps_the_file(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a)
    url = f"{API}/reports/{r['id']}/entered-in-error"
    out = client.post(url, headers=w["dhead"], json={"reason": "Belongs to someone else"})
    assert out.status_code == 200 and out.json()["entered_in_error"] is True
    assert client.get(f"{API}/me/patients/{w['profile']['id']}/reports", headers=w["pat"]).json() == []
    assert client.get(f"{API}/me/reports/{r['id']}/file", headers=w["pat"]).status_code == 404
    sec = {s["key"]: s for s in chart(client, w["dhead"], a["id"])["sections"]}
    assert sec["reports"]["entries"] == []
    assert client.get(f"{API}/reports/{r['id']}/file", headers=w["dhead"]).content == PDF  # still available
    assert client.post(url, headers=w["dhead"], json={"reason": "twice"}).status_code == 409
    add = client.post(
        f"{API}/reports/{r['id']}/results",
        headers=w["dhead"],
        json={"results": [{"name": "Hb", "value": "1"}]},
    )
    assert add.status_code == 409


# ---------------- chart and cross-clinic consent ----------------


def test_reports_appear_in_the_chart_with_source(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    r = doctor_upload(client, w, a, lab_name="City Labs")
    client.post(
        f"{API}/reports/{r['id']}/results",
        headers=w["dhead"],
        json={"results": [{"name": "Hb", "value": "8", "ref_low": 12}]},
    )
    sec = {s["key"]: s for s in chart(client, w["dhead"], a["id"])["sections"]}
    e = sec["reports"]["entries"][0]
    assert sec["reports"]["available"] and "Complete blood count" in e["title"]
    assert "City Labs" in e["summary"] and "1 value(s) outside range" in e["summary"] and e["author"]["name"]


def test_other_clinics_reports_need_consent(client, two_tenants, db):
    w, a, _ = ordered(client, two_tenants, db)
    visit_elsewhere(client, two_tenants, db, w)
    cb = two_tenants["b"]["clinic"]["id"]
    pid = w["profile"]["id"]
    far = upload(client, f"{API}/me/patients/{pid}/reports", w["pat"], clinic_id=cb, title="Far report")
    url = f"{API}/reports/{far['id']}/file"
    assert client.get(url, headers=w["dhead"]).status_code == 404
    assert client.get(f"{API}/appointments/{a['id']}/reports", headers=w["dhead"]).json() == []
    consent = client.post(
        f"{API}/me/patients/{pid}/consents",
        headers=w["pat"],
        json={"clinic_id": w["c1"], "purpose": "Ongoing care"},
    ).json()
    assert client.get(url, headers=w["dhead"]).content == PDF
    listed = client.get(f"{API}/appointments/{a['id']}/reports", headers=w["dhead"]).json()
    assert [(x["id"], x["via_consent"]) for x in listed] == [(far["id"], True)]
    seen = db.execute(
        text(
            "select count(*) from audit_events where action = 'report.list' "
            "and details->>'consent_used' = 'true'"
        )
    ).scalar()
    assert seen == 1
    mark = client.post(
        f"{API}/reports/{far['id']}/entered-in-error", headers=w["dhead"], json={"reason": "nope"}
    )
    assert mark.status_code == 403  # consent lets a doctor read, not alter another clinic's records
    client.delete(f"{API}/me/patients/{pid}/consents/{consent['id']}", headers=w["pat"])
    assert client.get(url, headers=w["dhead"]).status_code == 404
