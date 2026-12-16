from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from tests.conftest import register_patient
from tests.test_appointments import API
from tests.test_billing import ask_refund, cancel, clinic_world, decide, invoice, pay
from tests.test_consultations import in_room
from tests.test_labs import doctor_upload
from tests.test_prescriptions import act, drafted
from tests.test_records import share


def get(client, headers, path, expect=200, **params):
    r = client.get(f"{API}{path}", headers=headers, params=params)
    assert r.status_code == expect, r.text
    return r.json()


def stats(report):
    return {s["label"]: s["value"] for s in report["stats"]}


def table(report, title):
    return next(t for t in report["tables"] if t["title"] == title)["rows"]


def times(db, checked, started, done):
    now = datetime.now(UTC)
    db.execute(
        text(
            "update appointments set checked_in_at = :a, consultation_started_at = :b, completed_at = :c, "
            "status = 'completed', start_at = :a, end_at = :c"
        ),
        {
            "a": now - timedelta(minutes=checked),
            "b": now - timedelta(minutes=started),
            "c": now - timedelta(minutes=done),
        },
    )
    db.commit()


def test_appointment_figures_reconcile_with_the_records(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    times(db, 40, 30, 10)
    r = get(client, w["admin"], "/analytics/appointments", clinic_id=w["c1"])
    s = stats(r)
    assert (s["Appointments"], s["New patients"], s["Returning patients"]) == ("1", "1", "0")
    assert (s["Average wait"], s["Average consultation"]) == ("10 min", "20 min")
    assert (s["Cancellation rate"], s["No-show rate"], s["Follow-ups completed"]) == ("0.0%", "0.0%", "—")
    assert sum(x[1] for x in table(r, "Appointments over time")) == 1
    assert table(r, "By doctor")[0][1:] == [1, 1, 0, 0]
    for group in ("week", "month"):
        g = get(client, w["admin"], "/analytics/appointments", clinic_id=w["c1"], group=group)
        assert sum(x[1] for x in table(g, "Appointments over time")) == 1


def test_an_empty_range_is_zeros_and_long_ranges_are_refused(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    r = get(
        client,
        w["admin"],
        "/analytics/appointments",
        clinic_id=w["c1"],
        date_from="2020-01-01",
        date_to="2020-01-31",
    )
    assert stats(r)["Appointments"] == "0" and stats(r)["No-show rate"] == "—"
    assert len(table(r, "Appointments over time")) == 31
    get(
        client,
        w["admin"],
        "/analytics/appointments",
        422,
        clinic_id=w["c1"],
        date_from="2020-01-01",
        date_to="2021-06-01",
    )
    get(
        client,
        w["admin"],
        "/analytics/appointments",
        422,
        clinic_id=w["c1"],
        date_from="2020-02-01",
        date_to="2020-01-01",
    )


def test_days_are_the_clinics_own(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    db.execute(
        text("update appointments set start_at = '2026-03-10T20:00:00Z', end_at = '2026-03-10T20:30:00Z'")
    )
    db.commit()
    r = get(
        client,
        w["admin"],
        "/analytics/appointments",
        clinic_id=w["c1"],
        date_from="2026-03-11",
        date_to="2026-03-11",
    )
    assert stats(r)["Appointments"] == "1"  # 01:30 on the 11th in Kolkata


def test_money_matches_the_billing_day_summary(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    first = pay(
        client, w, invoice(client, w, a, items=[{"service_id": w["service"], "quantity": 2}]), "735.98"
    )
    refund = ask_refund(client, w, first, "100")["refunds"][0]["id"]
    decide(client, w, refund)
    void = invoice(client, w, a, consultation=None, items=[{"service_id": w["service"]}])
    cancel(client, w, void)
    day = get(client, w["rec"], "/billing/summary", clinic_id=w["c1"])
    r = get(client, w["admin"], "/analytics/money", clinic_id=w["c1"])
    s = stats(r)
    assert Decimal(day["net"]) == Decimal("635.98")
    assert (s["Received"], s["Returned"], s["Net collected"]) == ("₹735.98", "₹100.00", "₹635.98")
    assert s["Billed"] == "₹735.98" and s["Refunds"] == "₹100.00" and s["Still owed"] == "₹0.00"
    assert table(r, "Billed by service") == [["Consultation", 1, 500.0], ["Dressing", 2, 235.98]]
    assert table(r, "Billed by doctor")[0][1] == 735.98
    other = get(client, w["admin"], "/analytics/money", clinic_id=w["c1"], doctor_id=w["doctor"]["id"])
    assert stats(other)["Received"] == "₹735.98"


def test_reports_are_for_admins_of_that_organisation(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    for path in (
        "/analytics/appointments",
        "/analytics/money",
        "/analytics/appointments/export",
        "/analytics/thresholds",
    ):
        get(client, w["rec"], path, 403, clinic_id=w["c1"])
        get(client, w["dhead"], path, 403, clinic_id=w["c1"])
        get(client, two_tenants["b"]["admin"], path, 404, clinic_id=w["c1"])
    get(client, w["rec"], "/analytics/workload", 403)


def test_csv_export_is_safe_for_spreadsheets_and_audited(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    db.execute(
        text(
            "update users set full_name = '=HYPERLINK(\"x\")' where id in (select user_id from doctor_profiles)"
        )
    )
    db.commit()
    r = client.get(f"{API}/analytics/appointments/export", headers=w["admin"], params={"clinic_id": w["c1"]})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "'=HYPERLINK" in r.text and '\n"=HYPERLINK' not in r.text
    assert db.scalar(text("select count(*) from audit_events where action = 'analytics.export'")) == 1


def test_follow_up_completion_and_doctor_workload(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    rx = act(client, w, rx, "review")
    act(client, w, rx, "issue", version=rx["version"])
    db.execute(text("alter table prescriptions disable trigger user"))
    soon = datetime.now(UTC).date() + timedelta(days=5)
    db.execute(text("update prescriptions set follow_up_date = :d"), {"d": soon})
    db.commit()
    r = get(client, w["dhead"], "/analytics/workload")
    assert stats(r)["Follow-ups coming due"] == "1" and table(r, "Follow-ups coming due")[0][0] == str(soon)
    assert not any("₹" in str(x) for x in r["stats"])
    past = datetime.now(UTC).date() - timedelta(days=20)
    db.execute(text("update prescriptions set follow_up_date = :d"), {"d": past})
    db.execute(text("alter table prescriptions enable trigger user"))
    db.commit()
    wide = {"clinic_id": w["c1"], "date_from": str(past - timedelta(days=1))}
    assert (
        stats(get(client, w["admin"], "/analytics/appointments", **wide))["Follow-ups completed"]
        == "0.0% (0 of 1)"
    )


def limit(client, w, expect=200, headers=None, **body):
    body = {"clinic_id": w["c1"], "measure": "bp_systolic", "direction": "above", "value": 140, **body}
    r = client.put(f"{API}/analytics/thresholds", headers=headers or w["admin"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def record_bp(client, w, a, systolic=150, diastolic=95):
    url = f"{API}/appointments/{a['id']}/vitals"
    r = client.post(url, headers=w["dhead"], json={"bp_systolic": systolic, "bp_diastolic": diastolic})
    assert r.status_code == 201, r.text


def series(client, w, a, key):
    return [s for s in get(client, w["dhead"], f"/appointments/{a['id']}/health-trends") if s["key"] == key]


def test_limits_flag_readings_for_the_doctor_only(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    record_bp(client, w, a)
    assert series(client, w, a, "blood_pressure")[0]["points"][0]["flags"] == []  # nothing is preset
    assert get(client, w["dhead"], "/analytics/review-list") == []
    limit(client, w, 403, headers=w["dhead"])
    limit(client, w)
    (flag,) = series(client, w, a, "blood_pressure")[0]["points"][0]["flags"]
    assert flag == "systolic above this clinic's limit of 140 mmHg, for review"
    (item,) = get(client, w["dhead"], "/analytics/review-list")
    assert item["reading"] == "150/95 mmHg" and item["appointment_id"] == a["id"]
    mine = get(client, w["pat"], f"/me/patients/{w['profile']['id']}/health-trends")
    assert all(p["flags"] == [] for s in mine for p in s["points"])
    limit(client, w, active=False)
    assert get(client, w["dhead"], "/analytics/review-list") == []
    assert db.scalar(text("select count(*) from audit_events where action = 'threshold.save'")) == 2


def test_limits_offer_sensible_directions_and_never_mix_units(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    limit(client, w, 422, measure="hdl", direction="above", unit="mg/dL")
    limit(client, w, 422, measure="hba1c", value=6)  # no unit
    limit(client, w, measure="fasting_glucose", value=100, unit="mg/dL")
    report = doctor_upload(client, w, a)
    r = client.post(
        f"{API}/reports/{report['id']}/results",
        headers=w["dhead"],
        json={"results": [{"name": "Fasting glucose", "value": "180", "unit": "mmol/L"}]},
    )
    assert r.status_code == 201, r.text
    assert series(client, w, a, "fasting_glucose")[0]["points"][0]["flags"] == []
    limit(client, w, measure="fasting_glucose", value=100, unit="MMOL/L")
    assert series(client, w, a, "fasting_glucose")[0]["points"][0]["flags"]


def test_doctor_trends_follow_sharing_consent(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    record_bp(client, w, a)
    # the same reading, as if another clinic of this group had taken it
    other = client.post(f"{API}/clinics", headers=w["admin"], json={"name": "Second Branch", "code": "SB"})
    assert other.status_code == 201, other.text
    db.execute(text("alter table vitals disable trigger user"))
    db.execute(text("update vitals set clinic_id = :c"), {"c": other.json()["id"]})
    db.execute(text("alter table vitals enable trigger user"))
    db.commit()
    assert series(client, w, a, "blood_pressure")[0]["points"] == []
    share(client, w, record_types=["vitals"])
    assert len(series(client, w, a, "blood_pressure")[0]["points"]) == 1
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    get(client, stranger, f"/appointments/{a['id']}/health-trends", 403)
    get(client, two_tenants["b"]["admin"], f"/appointments/{a['id']}/health-trends", 403)
