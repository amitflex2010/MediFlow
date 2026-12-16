from sqlalchemy import text

from tests.conftest import register_patient
from tests.test_appointments import API
from tests.test_consultations import finalize, in_room, ready, vit
from tests.test_labs import PDF, doctor_upload, upload
from tests.test_prescriptions import act, create, put


def get(client, w, path, headers=None, expect=200, **params):
    url = f"{API}/me/patients/{w['profile']['id']}/{path}"
    r = client.get(url, headers=headers or w["pat"], params=params)
    assert r.status_code == expect, r.text
    return r.json()


def trends(client, w, **params):
    out: dict = {}
    for s in get(client, w, "health-trends", **params):
        out.setdefault(s["key"], []).append(s)
    return out


def results(client, w, report_id, *lines):
    r = client.post(f"{API}/reports/{report_id}/results", headers=w["dhead"], json={"results": list(lines)})
    assert r.status_code == 201, r.text
    return r.json()


def make_adult_child(db, w):
    db.execute(
        text("update patients set relationship = 'child', date_of_birth = '2000-01-01' where id = :i"),
        {"i": w["profile"]["id"]},
    )
    db.commit()


# ---------------- health trends ----------------


def test_trends_show_dated_values_units_and_source(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    empty = trends(client, w)
    assert set(empty) >= {"blood_pressure", "weight", "bmi", "fasting_glucose", "hba1c", "ldl"}
    assert all(s["points"] == [] for group in empty.values() for s in group)  # missing is not "normal"

    vit(client, w, a, bp_systolic=128, bp_diastolic=82, weight=70, height=175)
    r = doctor_upload(client, w, a, lab_name="City Labs")
    done = results(
        client,
        w,
        r["id"],
        {"name": "Glucose (fasting)", "value": "104", "unit": "mg/dL", "ref_low": 70, "ref_high": 100},
        {"name": "fasting  glucose", "value": "5.8", "unit": "mmol/L"},
        {"name": "HbA1c", "value": "6.1", "unit": "%"},
        {"name": "HbA1c", "value": "not done", "unit": "%"},
        {"name": "Glucose (random)", "value": "180", "unit": "mg/dL"},
    )
    t = trends(client, w)
    bp = t["blood_pressure"][0]
    assert bp["unit"] == "mmHg" and (bp["points"][0]["value"], bp["points"][0]["value2"]) == (128, 82)
    assert bp["points"][0]["source"] and bp["points"][0]["at"]
    assert t["weight"][0]["points"][0]["value"] == 70 and t["bmi"][0]["points"][0]["value"] == 22.9
    glucose = {s["unit"]: s["points"] for s in t["fasting_glucose"]}
    assert set(glucose) == {"mg/dL", "mmol/L"}  # never joined
    assert glucose["mg/dL"][0]["ref_high"] == 100 and "City Labs" in glucose["mg/dL"][0]["source"]
    assert [p["value"] for p in t["hba1c"][0]["points"]] == [6.1]  # words are not plotted

    lab_only = trends(client, w, date_to="2026-12-01")
    assert lab_only["hba1c"][0]["points"] and lab_only["weight"][0]["points"] == []  # report is dated 1 Dec
    assert trends(client, w, date_from="2999-01-01")["hba1c"][0]["points"] == []

    hba1c = next(x for x in done["results"] if x["name"] == "HbA1c" and x["value"] == "6.1")
    client.post(f"{API}/results/{hba1c['id']}/void", headers=w["dhead"], json={"reason": "typo"})
    assert trends(client, w)["hba1c"][0]["points"] == []
    client.post(f"{API}/reports/{r['id']}/entered-in-error", headers=w["dhead"], json={"reason": "wrong"})
    assert trends(client, w)["fasting_glucose"][0]["points"] == []


# ---------------- dashboard ----------------


def test_dashboard_lists_what_is_coming_and_pending(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    d = get(client, w, "dashboard")
    assert d["records_open"] is True and [x["id"] for x in d["upcoming"]] == [a["id"]]
    assert any("Verify" in x["text"] or "address" in x["text"] for x in d["actions"])
    assert all(x["link"].startswith("/my/") for x in d["actions"])
    doctor_upload(client, w, a)
    d = get(client, w, "dashboard")
    assert [x["title"] for x in d["reports"]] == ["Complete blood count"]


def test_follow_up_reminder_until_it_is_booked(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    c = ready(client, w, a)
    finalize(client, w, a, c["version"])
    rx = create(client, w, a)
    rx = put(client, w, rx, items=[], advice="Rest", follow_up_date="2027-01-10")
    rx = act(client, w, rx, "review", version=rx["version"])
    act(client, w, rx, "issue", version=rx["version"])
    d = get(client, w, "dashboard")
    assert d["follow_ups"][0]["due"] == "2027-01-10" and len(d["prescriptions"]) == 1
    db.execute(  # a later visit with the same doctor counts as booked
        text(
            "insert into appointments select (jsonb_populate_record(a, jsonb_build_object("
            "'id', gen_random_uuid(), 'reference', 'APT-TEST-NEXT', 'reservation_id', null, 'queue_day', null, 'queue_number', null, 'status', 'confirmed', "
            "'start_at', a.start_at + interval '20 days', 'end_at', a.end_at + interval '20 days'))).* "
            "from appointments a where a.id = :i"
        ),
        {"i": a["id"]},
    )
    db.commit()
    assert get(client, w, "dashboard")["follow_ups"] == []


def test_portal_data_is_private(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    for path in ("dashboard", "health-trends"):
        get(client, w, path, headers=stranger, expect=404)
        get(client, w, path, headers=w["dhead"], expect=403)


# ---------------- a child who has grown up ----------------


def test_adult_childs_records_close_to_the_parent_but_booking_stays(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    pid = w["profile"]["id"]
    r = doctor_upload(client, w, a)
    mine = upload(client, f"{API}/me/patients/{pid}/reports", w["pat"], clinic_id=w["c1"], content=PDF + b" ")
    consents = f"{API}/me/patients/{pid}/consents"
    consent = client.post(consents, headers=w["pat"], json={"clinic_id": w["c1"], "purpose": "Care"}).json()
    make_adult_child(db, w)

    profile = client.get(f"{API}/me/patients", headers=w["pat"]).json()[0]
    assert profile["records_open"] is False
    own = f"{API}/me/patients/{pid}"
    assert client.patch(own, headers=w["pat"], json={"date_of_birth": "2015-01-01"}).status_code == 403
    same = {"date_of_birth": "2000-01-01", "last_name": "Rao"}  # other details can still change
    assert client.patch(own, headers=w["pat"], json=same).status_code == 200
    for path in ("timeline", "health-trends", "access-history", "reports", "lab-orders", "prescriptions"):
        assert get(client, w, path, expect=403)["error"]["code"] == "adult_dependant"
    for path in (f"/me/reports/{r['id']}/file", f"/me/documents/{mine['id']}/history"):
        assert client.get(f"{API}{path}", headers=w["pat"]).status_code == 403
    assert client.post(f"{API}/me/documents/{mine['id']}/withdraw", headers=w["pat"]).status_code == 403
    upload(client, f"{API}/me/patients/{pid}/reports", w["pat"], 403, clinic_id=w["c1"], content=PDF + b"  ")
    body = {"clinic_id": w["c1"], "purpose": "Care"}
    assert client.post(consents, headers=w["pat"], json=body).status_code == 403
    assert client.get(consents, headers=w["pat"]).status_code == 200  # can still see and stop a share
    assert client.delete(f"{consents}/{consent['id']}", headers=w["pat"]).status_code == 200

    d = get(client, w, "dashboard")
    assert d["records_open"] is False and d["upcoming"]  # appointments stay
    assert d["reports"] == [] and d["prescriptions"] == [] and d["follow_ups"] == []
    assert not any("Tests ordered" in x["text"] for x in d["actions"])


def test_other_adults_in_the_family_are_unaffected(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    db.execute(
        text("update patients set relationship = 'spouse', date_of_birth = '1990-01-01' where id = :i"),
        {"i": w["profile"]["id"]},
    )
    db.commit()
    assert get(client, w, "timeline")["total"] >= 0


# ---------------- finding a doctor ----------------


def test_search_by_specialization_and_clinic(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    search = f"{API}/discover/doctors"
    filters = client.get(f"{API}/discover/filters", headers=w["pat"]).json()
    assert [c["id"] for c in filters["clinics"]] == [w["c1"]]
    for name in filters["specializations"]:
        found = client.get(search, headers=w["pat"], params={"specialization": name}).json()
        assert found and all(name in d["specializations"] for d in found)
    assert client.get(search, headers=w["pat"], params={"specialization": "Nothing"}).json() == []
    assert client.get(f"{API}/discover/filters", headers=w["dhead"]).status_code == 403
