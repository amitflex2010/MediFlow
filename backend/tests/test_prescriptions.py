import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import make_doctor, register_patient
from tests.test_appointments import API
from tests.test_consultations import finalize, in_room, item, ready, start, url
from tests.test_doctor_workspace import SECOND, chart


def med(client, w, q="Paracetamol"):
    r = client.get(f"{API}/medicines", headers=w["dhead"], params={"q": q})
    assert r.status_code == 200, r.text
    return r.json()


def line(m=None, **over):
    base = {"dose": "1 tablet", "frequency": "twice daily", "duration_days": 5, "food": "after_food"}
    if m is not None:
        base["medicine_id"] = m["id"]
    base.update(over)
    return base


def rx_url(rx_id, tail=""):
    return f"{API}/prescriptions/{rx_id}{tail}"


def create(client, w, a, expect=200):
    r = client.post(f"{API}/appointments/{a['id']}/prescription", headers=w["dhead"])
    assert r.status_code == expect, r.text
    return r.json()


def put(client, w, rx, expect=200, **body):
    r = client.put(rx_url(rx["id"]), headers=w["dhead"], json={"version": rx["version"], **body})
    assert r.status_code == expect, r.text
    return r.json()


def act(client, w, rx, verb, expect=200, **body):
    r = client.post(rx_url(rx["id"], f"/{verb}"), headers=w["dhead"], json=body or None)
    assert r.status_code == expect, r.text
    return r.json()


def drafted(client, two_tenants, db, finalized=True):
    """Doctor with a (finalized) consultation and a draft prescription holding one medicine."""
    w, a = in_room(client, two_tenants, db)
    c = ready(client, w, a)
    if finalized:
        finalize(client, w, a, c["version"], complete_appointment=False)
    rx = create(client, w, a)
    rx = put(
        client,
        w,
        rx,
        items=[line(med(client, w)[0], instructions="Do not exceed 4 a day")],
        advice="Rest and fluids",
        follow_up_note="Review if fever persists",
    )
    return w, a, rx


def issued(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    rx = act(client, w, rx, "review")
    rx = act(client, w, rx, "issue", version=rx["version"])
    return w, a, rx


# ---------------- catalogue ----------------


def test_medicine_search_and_catalogue_management(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    hits = med(client, w, "paracet")
    assert {h["strength"] for h in hits} == {"500 mg", "650 mg"} and hits[0]["scope"] == "platform"
    assert hits[0]["display"].startswith("Paracetamol 500 mg tablet")
    assert med(client, w, "") == []  # no browsing without a query for doctors
    admin = w["admin"]
    r = client.post(
        f"{API}/medicines",
        headers=admin,
        json={
            "generic_name": "Zincovit",
            "brand_name": "Zincovit",
            "strength": "1 tablet",
            "dosage_form": "Tablet",
        },
    )
    assert r.status_code == 201 and r.json()["scope"] == "clinic"
    dup = client.post(
        f"{API}/medicines",
        headers=admin,
        json={
            "generic_name": "zincovit",
            "brand_name": "ZINCOVIT",
            "strength": "1 tablet",
            "dosage_form": "tablet",
        },
    )
    assert dup.status_code == 409
    assert [m["generic_name"] for m in med(client, w, "zinc")] == ["Zincovit"]
    off = client.patch(f"{API}/medicines/{r.json()['id']}", headers=admin, json={"active": False})
    assert off.status_code == 200 and off.json()["active"] is False
    assert med(client, w, "zinc") == []
    listed = client.get(
        f"{API}/medicines", headers=admin, params={"q": "zinc", "include_inactive": True}
    ).json()
    assert len(listed) == 1
    platform = med(client, w, "paracet")[0]
    assert (
        client.patch(f"{API}/medicines/{platform['id']}", headers=admin, json={"active": False}).status_code
        == 404
    )
    assert (
        client.post(f"{API}/medicines", headers=w["dhead"], json={"generic_name": "Nope drug"}).status_code
        == 403
    )
    assert (
        client.post(f"{API}/medicines", headers=w["rec"], json={"generic_name": "Nope drug"}).status_code
        == 403
    )
    other = two_tenants["b"]["admin"]
    assert (
        client.get(f"{API}/medicines", headers=other, params={"q": "zinc", "include_inactive": True}).json()
        == []
    )


# ---------------- lifecycle ----------------


def test_create_needs_a_consultation_and_is_idempotent(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    assert create(client, w, a, 409)["error"]["code"] == "no_consultation"
    start(client, w, a)
    rx = create(client, w, a)
    assert rx["status"] == "draft" and rx["reference"].startswith("RX-") and rx["revision"] == 1
    assert rx["clinic_id"] == w["c1"] and rx["patient_id"] == w["profile"]["id"] and rx["doctor_name"]
    assert create(client, w, a)["id"] == rx["id"]
    got = client.get(f"{API}/appointments/{a['id']}/prescription", headers=w["dhead"])
    assert got.status_code == 200 and got.json()["id"] == rx["id"]


def test_edit_review_issue_flow_and_review_is_required(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    assert (
        rx["status"] == "draft"
        and rx["items"][0]["position"] == 1
        and rx["items"][0]["name"].startswith("Paracetamol")
    )
    assert act(client, w, rx, "issue", 409, version=rx["version"])["error"]["code"] == "review_required"
    rx = act(client, w, rx, "review")
    assert rx["status"] == "reviewed" and rx["reviewed_at"]
    edited = put(client, w, rx, advice="Rest, fluids and a light diet")
    assert edited["status"] == "draft" and edited["reviewed_at"] is None  # an edit needs a fresh review
    rx = act(client, w, edited, "review")
    done = act(client, w, rx, "issue", version=rx["version"])
    assert done["status"] == "issued" and done["issued_at"] and len(done["content_hash"]) == 64
    assert done["actions"] == ["amend", "download"]
    kinds = [h["kind"] for h in done["history"]]
    assert kinds[0] == "created" and "reviewed" in kinds and kinds[-1] == "issued"


def test_stale_versions_and_empty_prescriptions_are_refused(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    stale = client.put(
        rx_url(rx["id"]), headers=w["dhead"], json={"version": rx["version"] - 1, "advice": "x"}
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_version"
    blank = put(client, w, rx, items=[], advice=None)
    assert act(client, w, blank, "review", 422)["error"]["code"] == "empty_prescription"
    advice_only = put(client, w, blank, advice="Drink plenty of water")
    assert (
        act(client, w, advice_only, "review")["status"] == "reviewed"
    )  # non-medication advice is a valid prescription


def test_item_validation_and_free_text_medicines(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    free = put(client, w, rx, items=[line(name="Herbal tonic", strength="5 ml", dosage_form="Syrup")])
    assert free["items"][0]["medicine_id"] is None and free["items"][0]["name"] == "Herbal tonic"
    for bad in (
        [{"dose": "1", "frequency": "daily"}],
        [
            line(name="X"),
        ],
        [line(med(client, w)[0], name="both")],
        [line(name="Valid one", duration_days=0)],
        [line(name="Valid one", food="whenever")],
        [line(name="Valid one", start_date="2026-05-10", end_date="2026-05-01")],
        [line(medicine_id="00000000-0000-0000-0000-000000000009")],
    ):
        r = client.put(rx_url(rx["id"]), headers=w["dhead"], json={"version": free["version"], "items": bad})
        assert r.status_code == 422, bad
    assert client.get(rx_url(rx["id"]), headers=w["dhead"]).json()["items"][0]["name"] == "Herbal tonic"
    inactive = client.post(
        f"{API}/medicines", headers=w["admin"], json={"generic_name": "Retired drug"}
    ).json()
    client.patch(f"{API}/medicines/{inactive['id']}", headers=w["admin"], json={"active": False})
    r = client.put(
        rx_url(rx["id"]), headers=w["dhead"], json={"version": free["version"], "items": [line(inactive)]}
    )
    assert r.status_code == 422


def test_issue_needs_a_finalized_consultation(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db, finalized=False)
    rx = act(client, w, rx, "review")
    r = act(client, w, rx, "issue", 409, version=rx["version"])
    assert r["error"]["code"] == "consultation_not_finalized"
    c = client.get(url(a), headers=w["dhead"]).json()
    finalize(client, w, a, c["version"], complete_appointment=False)
    assert act(client, w, rx, "issue", version=rx["version"])["status"] == "issued"


def test_allergy_and_duplicate_warnings_must_be_acknowledged(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    item(client, w, a, "allergy", "Paracetamol", detail="Hives")
    c = ready(client, w, a)
    finalize(client, w, a, c["version"], complete_appointment=False)
    rx = create(client, w, a)
    pm = med(client, w)
    rx = put(client, w, rx, items=[line(pm[0]), line(pm[0])])
    assert {x["kind"] for x in rx["warnings"]} == {"allergy", "duplicate"}
    rx = act(client, w, rx, "review")
    blocked = act(client, w, rx, "issue", 409, version=rx["version"])
    assert blocked["error"]["code"] == "warnings_unacknowledged" and blocked["error"]["details"]["warnings"]
    done = act(client, w, rx, "issue", version=rx["version"], acknowledge_warnings=True)
    assert done["status"] == "issued"
    issued_event = next(h for h in done["history"] if h["kind"] == "issued")
    assert issued_event["details"]["warnings_acknowledged"]


def test_discard_a_draft(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    gone = act(client, w, rx, "discard")
    assert gone["status"] == "discarded" and gone["actions"] == []
    assert put(client, w, gone, 409, advice="x")["error"]["code"] == "prescription_locked"
    assert create(client, w, a)["id"] != rx["id"]  # a fresh draft can be started


# ---------------- issued prescriptions are frozen; amendments ----------------


def test_issued_prescription_cannot_be_edited_in_the_api_or_database(client, two_tenants, db):
    w, a, rx = issued(client, two_tenants, db)
    assert put(client, w, rx, 409, advice="Silent change")["error"]["code"] == "prescription_locked"
    assert act(client, w, rx, "discard", 409)["error"]["code"] == "invalid_transition"
    for sql in (
        "update prescriptions set advice = 'x' where id = :i",
        "update prescriptions set status = 'draft' where id = :i",
        "delete from prescriptions where id = :i",
        "update prescription_items set dose = '99' where prescription_id = :i",
        "delete from prescription_items where prescription_id = :i",
        "insert into prescription_items (id, prescription_id, position, name, dose, frequency) values (gen_random_uuid(), :i, 9, 'x', '1', 'daily')",
        "update prescription_events set kind = 'x' where prescription_id = :i",
        "delete from prescription_events where prescription_id = :i",
    ):
        with pytest.raises(DBAPIError):
            db.execute(text(sql), {"i": rx["id"]})
        db.rollback()


def test_amendment_preserves_the_original_and_supersedes_it_on_issue(client, two_tenants, db):
    w, a, original = issued(client, two_tenants, db)
    rx = client.post(rx_url(original["id"], "/amend"), headers=w["dhead"], json={"reason": "Dose corrected"})
    assert rx.status_code == 201, rx.text
    new = rx.json()
    assert new["revision"] == 2 and new["reference"] == original["reference"] and new["status"] == "draft"
    assert new["supersedes_id"] == original["id"] and new["amendment_reason"] == "Dose corrected"
    assert len(new["items"]) == 1 and new["advice"] == original["advice"]
    # the original is still the issued one while the amendment is a draft
    assert client.get(rx_url(original["id"]), headers=w["dhead"]).json()["status"] == "issued"
    again = client.post(rx_url(original["id"], "/amend"), headers=w["dhead"], json={"reason": "Another one"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "amendment_in_progress"
    new = put(client, w, new, items=[line(med(client, w)[0], dose="2 tablets")])
    new = act(client, w, new, "review")
    done = act(client, w, new, "issue", version=new["version"])
    assert done["status"] == "issued" and done["display_reference"].endswith("(revision 2)")
    old = client.get(rx_url(original["id"]), headers=w["dhead"]).json()
    assert old["status"] == "superseded" and old["superseded_by"] == done["id"] and old["superseded_at"]
    assert old["items"][0]["dose"] == "1 tablet"  # original content untouched
    assert old["actions"] == ["download"] and old["content_hash"] == original["content_hash"]
    kinds = [(h["revision"], h["kind"]) for h in done["history"]]
    assert (
        (1, "issued") in kinds
        and (1, "superseded") in kinds
        and (2, "amended") in kinds
        and (2, "issued") in kinds
    )
    with pytest.raises(DBAPIError):
        db.execute(text("update prescriptions set advice = 'x' where id = :i"), {"i": original["id"]})
    db.rollback()
    r = client.post(rx_url(original["id"], "/amend"), headers=w["dhead"], json={"reason": "Too late now"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"


def test_only_one_issued_prescription_per_consultation(client, two_tenants, db):
    w, a, rx = issued(client, two_tenants, db)
    r = client.post(f"{API}/appointments/{a['id']}/prescription", headers=w["dhead"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_issued"
    assert r.json()["error"]["details"]["prescription_id"] == rx["id"]


# ---------------- authorization ----------------


def test_only_the_treating_verified_doctor_can_prescribe(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    _, other = make_doctor(client, two_tenants["a"]["admin"], [w["c1"]], **SECOND)
    assert client.get(rx_url(rx["id"]), headers=other).status_code == 404
    assert client.put(rx_url(rx["id"]), headers=other, json={"version": 1}).status_code == 404
    assert client.post(f"{API}/appointments/{a['id']}/prescription", headers=other).status_code == 404
    for who in (w["rec"], w["admin"], w["pat"], two_tenants["b"]["admin"]):
        assert client.get(rx_url(rx["id"]), headers=who).status_code == 403
        assert client.post(f"{API}/appointments/{a['id']}/prescription", headers=who).status_code == 403
        assert client.post(rx_url(rx["id"], "/review"), headers=who).status_code == 403
        assert client.post(rx_url(rx["id"], "/issue"), headers=who, json={"version": 1}).status_code == 403
    # a doctor who loses verification can no longer issue
    rx = act(client, w, rx, "review")
    db.execute(text("update doctor_profiles set verification_status = 'rejected'"))
    db.commit()
    assert act(client, w, rx, "issue", 403, version=rx["version"])["error"]["code"] == "forbidden"


def test_doctor_deactivated_at_the_clinic_cannot_issue(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    rx = act(client, w, rx, "review")
    db.execute(text("update doctor_clinics set status = 'inactive'"))
    db.commit()
    assert act(client, w, rx, "issue", 403, version=rx["version"])["error"]["code"] == "forbidden"


# ---------------- PDF and patient access ----------------


def test_pdf_is_generated_from_the_issued_snapshot_and_audited(client, two_tenants, db):
    w, a, rx = issued(client, two_tenants, db)
    assert client.get(rx_url(rx["id"], "/pdf"), headers=w["rec"]).status_code == 403
    r = client.get(rx_url(rx["id"], "/pdf"), headers=w["dhead"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and "no-store" in r.headers["cache-control"]
    assert rx["reference"] in r.headers["content-disposition"]
    # changing the doctor's profile afterwards must not change the issued document's source
    snap_before = db.execute(
        text("select snapshot from prescriptions where id = :i"), {"i": rx["id"]}
    ).scalar()
    db.execute(text("update doctor_profiles set registration_number = 'CHANGED-999'"))
    db.execute(text("update clinics set name = 'Renamed Clinic'"))
    db.commit()
    assert (
        db.execute(text("select snapshot from prescriptions where id = :i"), {"i": rx["id"]}).scalar()
        == snap_before
    )
    assert (
        snap_before["doctor"]["registration_number"] != "CHANGED-999"
        and snap_before["clinic"]["name"] != "Renamed Clinic"
    )
    assert client.get(rx_url(rx["id"], "/pdf"), headers=w["dhead"]).status_code == 200
    n = db.execute(text("select count(*) from audit_events where action = 'prescription.download'")).scalar()
    assert n == 2


def test_pdf_text_covers_the_prescription_and_marks_superseded(client, two_tenants, db):
    from app.modules.prescriptions import pdf

    w, a, rx = issued(client, two_tenants, db)
    snap = db.execute(
        text("select snapshot, content_hash from prescriptions where id = :i"), {"i": rx["id"]}
    ).one()
    data = pdf.render(snap[0], "issued", snap[1])
    assert data.startswith(b"%PDF") and len(data) > 1500
    old = pdf.render(snap[0], "superseded", snap[1], 2)
    assert old.startswith(b"%PDF") and old != data
    weird = {**snap[0], "advice": "रोज़ पानी पिएं <b>& more</b>"}
    assert pdf.render(weird, "issued", snap[1]).startswith(
        b"%PDF"
    )  # unsupported scripts and markup do not break it


def test_pdf_fonts_cover_indian_scripts_and_mark_what_they_cannot():
    from app.modules.prescriptions import fonts

    fonts.register()
    for script, family in (
        ("नमस्ते", "NotoSansDevanagari"),
        ("বাংলা", "NotoSansBengali"),
        ("தமிழ்", "NotoSansTamil"),
        ("తెలుగు", "NotoSansTelugu"),
        ("ಕನ್ನಡ", "NotoSansKannada"),
        ("മലയാളം", "NotoSansMalayalam"),
        ("ગુજરાતી", "NotoSansGujarati"),
        ("ਪੰਜਾਬੀ", "NotoSansGurmukhi"),
        ("ଓଡ଼ିଆ", "NotoSansOriya"),
    ):
        assert fonts.runs(script) == [(family, script)]
    assert [f for f, _ in fonts.runs("Dose: दो गोली daily")] == ["NotoSans", "NotoSansDevanagari", "NotoSans"]
    assert "?" in "".join(part for _, part in fonts.runs("اردو 🙂"))  # not covered: shown, never dropped
    assert fonts.markup("<b>&") == "&lt;b&gt;&amp;"


def patient_rx(client, w, rx_id, tail="", expect=200):
    r = client.get(f"{API}/me/prescriptions/{rx_id}{tail}", headers=w["pat"])
    assert r.status_code == expect, r.text
    return r


def test_patient_sees_only_issued_prescriptions_of_their_own_profiles(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    pid = w["profile"]["id"]
    assert (
        client.get(f"{API}/me/patients/{pid}/prescriptions", headers=w["pat"]).json() == []
    )  # drafts are private
    patient_rx(client, w, rx["id"], expect=404)
    rx = act(client, w, rx, "review")
    rx = act(client, w, rx, "issue", version=rx["version"])
    rows = client.get(f"{API}/me/patients/{pid}/prescriptions", headers=w["pat"]).json()
    assert len(rows) == 1 and rows[0]["is_new"] is True and rows[0]["medicines"][0].startswith("Paracetamol")
    seen = patient_rx(client, w, rx["id"]).json()
    assert (
        seen["status"] == "issued"
        and seen["history"] == []
        and seen["actions"] == []
        and seen["warnings"] == []
    )
    assert client.get(f"{API}/me/patients/{pid}/prescriptions", headers=w["pat"]).json()[0]["is_new"] is False
    pdf = patient_rx(client, w, rx["id"], "/pdf")
    assert pdf.content.startswith(b"%PDF")
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    assert client.get(f"{API}/me/prescriptions/{rx['id']}", headers=stranger).status_code == 404
    assert client.get(f"{API}/me/prescriptions/{rx['id']}/pdf", headers=stranger).status_code == 404
    assert client.get(f"{API}/me/patients/{pid}/prescriptions", headers=stranger).status_code == 404
    for who in (w["dhead"], w["rec"], w["admin"]):
        assert client.get(f"{API}/me/prescriptions/{rx['id']}", headers=who).status_code == 403


def test_patient_sees_history_with_superseded_revisions(client, two_tenants, db):
    w, a, original = issued(client, two_tenants, db)
    new = client.post(
        rx_url(original["id"], "/amend"), headers=w["dhead"], json={"reason": "Dose corrected"}
    ).json()
    new = act(client, w, put(client, w, new, advice="Updated advice"), "review")
    act(client, w, new, "issue", version=new["version"])
    rows = client.get(f"{API}/me/patients/{w['profile']['id']}/prescriptions", headers=w["pat"]).json()
    assert [(r["revision"], r["status"]) for r in rows] == [(2, "issued"), (1, "superseded")]
    assert rows[1]["superseded_by"] == rows[0]["id"]
    assert patient_rx(client, w, original["id"], "/pdf").content.startswith(b"%PDF")


# ---------------- chart and audit ----------------


def test_issued_prescription_appears_in_the_chart_and_changes_are_audited(client, two_tenants, db):
    w, a, rx = issued(client, two_tenants, db)
    c = chart(client, w["dhead"], a["id"])
    sec = {s["key"]: s for s in c["sections"]}
    assert sec["prescriptions"]["available"] and len(sec["prescriptions"]["entries"]) == 1
    e = sec["prescriptions"]["entries"][0]
    assert rx["reference"] in e["title"] and e["author"]["name"] and e["source"]["clinic_id"] == w["c1"]
    actions = {
        r[0]
        for r in db.execute(text("select action from audit_events where action like 'prescription.%'")).all()
    }
    assert {"prescription.create", "prescription.review", "prescription.issue"} <= actions
