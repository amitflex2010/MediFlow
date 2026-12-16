import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import make_user, register_patient
from tests.test_appointments import API
from tests.test_consultations import in_room
from tests.test_portal import make_adult_child


def key():
    return uuid.uuid4().hex


def D(v):
    return Decimal(str(v))


def clinic_world(client, two_tenants, db):
    """A visit in progress, with the doctor's fees set and one taxed service on the price list."""
    w, a = in_room(client, two_tenants, db)
    db.execute(text("update doctor_clinics set consultation_fee = 500, follow_up_fee = 300"))
    db.commit()
    r = client.post(
        f"{API}/billing/services",
        headers=w["admin"],
        json={"clinic_id": w["c1"], "name": "Dressing", "price": "99.99", "tax_rate": "18"},
    )
    assert r.status_code == 201, r.text
    w["service"] = r.json()["id"]
    return w, a


def invoice(client, w, a=None, headers=None, expect=201, **over):
    body = {"clinic_id": w["c1"], "idempotency_key": key(), "consultation": "consultation", **over}
    if a:
        body["appointment_id"] = a["id"]
    r = client.post(f"{API}/invoices", headers=headers or w["rec"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def pay(client, w, inv, amount, expect=200, headers=None, method="cash", **over):
    body = {"amount": str(amount), "method": method, "idempotency_key": key(), **over}
    r = client.post(f"{API}/invoices/{inv['id']}/payments", headers=headers or w["rec"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def ask_refund(client, w, inv, amount, expect=200, kind="refund", payment=0, headers=None):
    body = {
        "payment_id": inv["payments"][payment]["id"],
        "kind": kind,
        "amount": str(amount),
        "reason": "Charged twice",
    }
    r = client.post(f"{API}/invoices/{inv['id']}/refunds", headers=headers or w["rec"], json=body)
    assert r.status_code == expect, r.text
    return r.json()


def decide(client, w, refund_id, expect=200, approve=True, headers=None):
    r = client.post(
        f"{API}/refunds/{refund_id}/decision", headers=headers or w["admin"], json={"approve": approve}
    )
    assert r.status_code == expect, r.text
    return r.json()


def cancel(client, w, inv, expect=200, headers=None):
    r = client.post(
        f"{API}/invoices/{inv['id']}/cancel", headers=headers or w["admin"], json={"reason": "Wrong fee"}
    )
    assert r.status_code == expect, r.text
    return r.json()


def test_totals_come_from_the_lines(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = invoice(client, w, a, items=[{"service_id": w["service"], "quantity": 3}])
    consult, dressing = inv["lines"]
    assert consult["description"].startswith("Consultation with ") and D(consult["amount"]) == 500
    assert D(dressing["tax"]) == D("53.99") and D(dressing["amount"]) == D("353.96")  # 299.97 + 18%
    assert (D(inv["subtotal"]), D(inv["tax"]), D(inv["total"])) == (D("799.97"), D("53.99"), D("853.96"))
    assert inv["status"] == "unpaid" and D(inv["balance"]) == D("853.96")
    assert inv["number"].startswith("INV-") and inv["number"].endswith("-000001")


def test_one_consultation_charge_per_visit_and_a_repeat_issues_once(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    k = key()
    first = invoice(client, w, a, idempotency_key=k)
    assert invoice(client, w, a, idempotency_key=k)["id"] == first["id"]
    assert invoice(client, w, a, expect=409)["error"]["code"] == "already_invoiced"
    extra = invoice(client, w, a, consultation=None, items=[{"service_id": w["service"]}])
    assert extra["number"].endswith("-000002")
    cancel(client, w, first)
    follow = invoice(client, w, a, consultation="follow_up")
    assert D(follow["total"]) == 300


def test_only_an_admin_discounts(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    over = {"consultation_discount": "50", "discount_reason": "Senior citizen"}
    assert invoice(client, w, a, expect=403, **over)["error"]["code"] == "discount_not_allowed"
    invoice(client, w, a, expect=422, headers=w["admin"], consultation_discount="50")
    invoice(client, w, a, expect=422, headers=w["admin"], consultation_discount="501", discount_reason="xyz")
    inv = invoice(client, w, a, headers=w["admin"], **over)
    assert D(inv["total"]) == 450 and D(inv["discount"]) == 50


def test_payments_are_recorded_once_and_never_overpaid(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = invoice(client, w, a)
    assert pay(client, w, inv, 200, expect=422)["error"]["code"] == "partial_not_allowed"
    assert pay(client, w, inv, 501, expect=422)["error"]["code"] == "overpayment"
    pay(client, w, inv, 500, expect=422, method="upi")  # no reference
    k = key()
    done = pay(client, w, inv, 500, idempotency_key=k, method="upi", reference="UPI123")
    again = pay(client, w, inv, 500, idempotency_key=k, method="upi", reference="UPI123")
    assert done["status"] == again["status"] == "paid" and len(again["payments"]) == 1
    assert pay(client, w, inv, 1, idempotency_key=k, expect=409)["error"]["code"] == "key_reused"
    pay(client, w, inv, 1, expect=422)


def test_part_payments_when_the_clinic_allows_them(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    settings = {"clinic_id": w["c1"], "allow_partial": True, "tax_registration": "29ABCDE1234F1Z5"}
    assert client.put(f"{API}/billing/settings", headers=w["rec"], json=settings).status_code == 403
    assert client.put(f"{API}/billing/settings", headers=w["admin"], json=settings).status_code == 200
    inv = invoice(client, w, a)
    assert pay(client, w, inv, 200)["status"] == "partly_paid"
    assert D(pay(client, w, inv, 300)["balance"]) == 0


def test_refund_needs_a_second_person_and_keeps_the_payment(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = pay(client, w, invoice(client, w, a), 500)
    assert cancel(client, w, inv, expect=409)["error"]["code"] == "money_held"
    asked = ask_refund(client, w, inv, 500)
    rid = asked["refunds"][0]["id"]
    assert asked["refund_waiting"] and D(asked["payments"][0]["refundable"]) == 0
    ask_refund(client, w, inv, 1, expect=422)  # nothing of the payment is left to ask for
    decide(client, w, rid, expect=403, headers=w["rec"])
    done = decide(client, w, rid)
    assert (
        done["status"] == "refunded" and D(done["balance"]) == 0 and D(done["payments"][0]["amount"]) == 500
    )
    decide(client, w, rid, expect=409)
    assert cancel(client, w, inv)["status"] == "cancelled"
    pay(client, w, inv, 500, expect=409)


def test_reversal_is_owed_again_and_rejection_frees_the_money(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = pay(client, w, invoice(client, w, a), 500)
    first = ask_refund(client, w, inv, 500, kind="reversal")["refunds"][0]["id"]
    rejected = decide(client, w, first, approve=False)
    assert rejected["status"] == "paid" and D(rejected["payments"][0]["refundable"]) == 500
    second = ask_refund(client, w, inv, 500, kind="reversal")["refunds"][1]["id"]
    after = decide(client, w, second)
    assert after["status"] == "unpaid" and D(after["balance"]) == 500
    assert pay(client, w, inv, 500)["status"] == "paid"


def test_an_admin_cannot_approve_their_own_request(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = pay(client, w, invoice(client, w, a), 500)
    rid = ask_refund(client, w, inv, 100, headers=w["admin"])["refunds"][0]["id"]
    assert decide(client, w, rid, expect=403)["error"]["code"] == "own_request"


def test_issued_money_records_cannot_be_edited_in_the_database(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    pay(client, w, invoice(client, w, a), 500)
    for sql in (
        "update invoices set total = 1",
        "delete from invoices",
        "update invoice_lines set amount = 1",
        "update payments set amount = 1",
        "delete from payments",
    ):
        with pytest.raises(DBAPIError):
            db.execute(text(sql))
        db.rollback()


def test_billing_is_closed_to_doctors_and_other_organisations(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = pay(client, w, invoice(client, w, a), 500)
    other = two_tenants["b"]["admin"]
    url = f"{API}/invoices/{inv['id']}"
    assert client.get(url, headers=w["dhead"]).status_code == 403
    for path in (url, f"{url}/pdf", f"{API}/payments/{inv['payments'][0]['id']}/receipt"):
        assert client.get(path, headers=other).status_code == 404
    listing = client.get(f"{API}/invoices", headers=other, params={"clinic_id": w["c1"]})
    assert listing.status_code == 404
    pay(client, w, inv, 1, expect=404, headers=other)
    cancel(client, w, inv, expect=404, headers=other)
    invoice(client, w, a, expect=404, headers=other)


def test_list_search_and_day_summary(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = invoice(client, w, a)
    extra = invoice(client, w, a, consultation=None, items=[{"service_id": w["service"]}])
    pay(client, w, inv, 500, method="card", reference="TXN1")

    def listed(**params):
        r = client.get(f"{API}/invoices", headers=w["rec"], params={"clinic_id": w["c1"], **params})
        assert r.status_code == 200, r.text
        return [x["number"] for x in r.json()]

    assert listed(status="pending") == [extra["number"]] and listed(status="paid") == [inv["number"]]
    assert listed(q=a["reference"]) and listed(q="asha") and listed(q=inv["number"]) == [inv["number"]]
    assert listed(q="nobody%") == []
    day = client.get(f"{API}/billing/summary", headers=w["rec"], params={"clinic_id": w["c1"]}).json()
    assert D(day["received"]) == 500 and D(day["net"]) == 500 and D(day["outstanding"]) == D(extra["total"])
    assert day["methods"][0]["method"] == "card"


def test_patient_sees_bills_and_downloads_them(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    inv = invoice(client, w, a)
    pid = w["profile"]["id"]
    mine = client.get(f"{API}/me/patients/{pid}/invoices", headers=w["pat"]).json()
    assert [x["number"] for x in mine] == [inv["number"]] and mine[0]["discount_reason"] is None
    todo = client.get(f"{API}/me/patients/{pid}/dashboard", headers=w["pat"]).json()["actions"]
    assert any(inv["number"] in x["text"] and x["link"] == "/my/bills" for x in todo)
    paid = pay(client, w, inv, 500)
    for path in (f"invoices/{inv['id']}/pdf", f"payments/{paid['payments'][0]['id']}/receipt"):
        r = client.get(f"{API}/me/{path}", headers=w["pat"])
        assert r.status_code == 200 and r.content.startswith(b"%PDF"), r.text
    assert client.get(f"{API}/invoices/{inv['id']}/pdf", headers=w["rec"]).content.startswith(b"%PDF")

    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    assert client.get(f"{API}/me/patients/{pid}/invoices", headers=stranger).status_code == 404
    assert client.get(f"{API}/me/invoices/{inv['id']}/pdf", headers=stranger).status_code == 404
    assert client.get(f"{API}/invoices/{inv['id']}", headers=w["pat"]).status_code == 403


def test_bills_of_a_grown_child_name_no_care(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    invoice(client, w, a, items=[{"service_id": w["service"]}])
    make_adult_child(db, w)
    url = f"{API}/me/patients/{w['profile']['id']}/invoices"
    lines = client.get(url, headers=w["pat"]).json()[0]["lines"]
    assert [x["description"] for x in lines] == ["Consultation", "Service"]


def test_cancelled_visits_and_foreign_patients_are_not_billed(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    db.execute(text("update appointments set status = 'cancelled'"))
    db.commit()
    assert invoice(client, w, a, expect=409)["error"]["code"] == "not_billable"
    invoice(
        client,
        w,
        expect=404,
        consultation=None,
        patient_id=str(uuid.uuid4()),
        items=[{"service_id": w["service"]}],
    )
    invoice(client, w, expect=422, patient_id=w["profile"]["id"])  # a fee needs a visit
    _, other_rec = make_user(client, w["admin"], "rec2@alpha.test", "receptionist", [w["c1"]])
    invoice(
        client, w, a, expect=201, headers=other_rec, consultation=None, items=[{"service_id": w["service"]}]
    )


def test_the_clinic_address_on_a_bill_reads_in_postal_order(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    address = {"line1": "12 Lake Road", "city": "Pune", "state": "Maharashtra", "postal_code": "411001"}
    r = client.patch(f"{API}/clinics/{w['c1']}", headers=w["admin"], json={"address": address})
    assert r.status_code == 200, r.text
    bill = invoice(client, w, a)
    stored = db.execute(text("select snapshot from invoices where id = :i"), {"i": bill["id"]}).scalar()
    assert stored["clinic"]["address_line"] == "12 Lake Road, Pune, Maharashtra, 411001"
