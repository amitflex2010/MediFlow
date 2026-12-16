from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.otp import DefaultOtpSender
from app.modules.notifications import service
from app.modules.notifications.delivery import RETRY_MINUTES, SmtpTransport, tick
from tests.conftest import register_patient
from tests.test_appointments import API, book, free_slots, status, world
from tests.test_billing import clinic_world, invoice, pay
from tests.test_consultations import in_room
from tests.test_labs import doctor_upload
from tests.test_portal import make_adult_child
from tests.test_prescriptions import act, drafted


class Outbox:
    def __init__(self, fail=False):
        self.fail, self.sent = fail, []

    def send(self, to, from_name, subject, body, message_id):
        if self.fail:
            raise ConnectionError("mail server is down")
        self.sent.append((to, from_name, subject, body))


def now(**delta):
    return datetime.now(UTC) + timedelta(**delta)


def rows(db, channel="email", event=None):
    sql = "select * from notifications where channel = :c" + (" and event = :e" if event else "")
    db.rollback()
    return db.execute(text(sql + " order by created_at"), {"c": channel, "e": event}).mappings().all()


def events(db, channel="email"):
    return [r["event"] for r in rows(db, channel)]


def booked(client, two_tenants, **kw):
    w = world(client, two_tenants, **kw)
    slots = free_slots(client, w["pat"], w)
    return w, book(client, w["pat"], w, slots[0]), slots


def test_booking_reschedule_and_cancel_each_tell_the_patient_once(client, two_tenants, db):
    w, a, slots = booked(client, two_tenants)
    assert events(db) == events(db, "in_app") == ["booking_confirmed"]
    mail = rows(db)[0]
    assert (
        a["reference"] in mail["body"] and "Fever" not in mail["body"] and "/my/appointments" in mail["body"]
    )
    r = client.post(
        f"{API}/appointments/{a['id']}/reschedule", headers=w["pat"], json={"start_at": slots[2]["start_at"]}
    )
    assert r.status_code == 200, r.text
    status(client, w["pat"], a["id"], "cancelled", reason="Travelling")
    assert events(db) == ["booking_confirmed", "rescheduled", "cancelled"]
    assert "Travelling" not in rows(db)[2]["body"]
    box = Outbox()
    assert tick(db, box, now(seconds=1)) == 3 and tick(db, box, now(seconds=2)) == 0
    assert [m[2] for m in box.sent] == ["Appointment confirmed", "Appointment moved", "Appointment cancelled"]


def test_a_request_is_confirmed_separately(client, two_tenants, db):
    w, a, _ = booked(client, two_tenants, approval=True)
    status(client, w["rec"], a["id"], "confirmed")
    assert events(db) == ["booking_requested", "booking_confirmed"]


def test_a_notification_fault_never_loses_the_booking(client, two_tenants, db, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("template engine down")

    monkeypatch.setattr(service, "deliver", broken)
    w, a, _ = booked(client, two_tenants)
    assert client.get(f"{API}/appointments/{a['id']}", headers=w["pat"]).json()["status"] == "confirmed"
    assert rows(db) == []


def due_in(db, hours, changed_hours_ago=48):
    db.execute(
        text("update appointments set start_at = :s, end_at = :e, updated_at = :u"),
        {"s": now(hours=hours), "e": now(hours=hours, minutes=30), "u": now(hours=-changed_hours_ago)},
    )
    db.commit()


def test_one_reminder_the_day_before(client, two_tenants, db):
    booked(client, two_tenants)
    due_in(db, 30)
    box = Outbox()
    tick(db, box)
    assert rows(db, event="reminder") == []
    due_in(db, 20)
    tick(db, box)
    tick(db, box)
    assert len(rows(db, event="reminder")) == 1
    assert [m[2] for m in box.sent].count("Appointment reminder") == 1


def test_no_reminder_for_a_booking_made_today_or_a_moved_visit(client, two_tenants, db):
    booked(client, two_tenants)
    due_in(db, 5, changed_hours_ago=0)
    tick(db, Outbox())
    assert rows(db, event="reminder") == []
    due_in(db, 20)
    tick(db, Outbox(fail=True))  # queued, not yet delivered
    db.execute(text("update appointments set status = 'cancelled'"))
    db.commit()
    box = Outbox()
    tick(db, box, now(hours=1))
    assert rows(db, event="reminder")[0]["status"] == "cancelled"
    assert "Appointment reminder" not in [m[2] for m in box.sent]


def test_failed_delivery_backs_off_then_waits_for_an_admin(client, two_tenants, db):
    w, _, _ = booked(client, two_tenants)
    bad = Outbox(fail=True)
    at = now(seconds=1)
    tick(db, bad, at)
    row = rows(db)[0]
    assert (row["status"], row["attempts"]) == ("pending", 1) and "mail server" in row["last_error"]
    tick(db, bad, at)  # not due yet
    assert rows(db)[0]["attempts"] == 1
    for wait in RETRY_MINUTES:
        at += timedelta(minutes=wait)
        tick(db, bad, at)
    row = rows(db)[0]
    assert (row["status"], row["attempts"]) == ("failed", len(RETRY_MINUTES) + 1)

    log = client.get(
        f"{API}/notifications", headers=w["admin"], params={"clinic_id": w["c1"], "status": "failed"}
    )
    assert [x["id"] for x in log.json()] == [str(row["id"])]
    url = f"{API}/notifications/{row['id']}/retry"
    assert client.post(url, headers=w["rec"]).status_code == 403
    assert client.post(url, headers=two_tenants["b"]["admin"]).status_code == 404
    assert client.post(url, headers=w["admin"]).status_code == 204
    assert client.post(url, headers=w["admin"]).status_code == 409
    box = Outbox()
    assert tick(db, box, now(seconds=1)) == 1


def test_inbox_and_turning_email_off(client, two_tenants, db):
    w, a, slots = booked(client, two_tenants)
    inbox = client.get(f"{API}/me/notifications", headers=w["pat"]).json()
    assert [x["subject"] for x in inbox] == ["Appointment confirmed"] and not inbox[0]["read"]
    assert client.get(f"{API}/me/notifications/unread", headers=w["pat"]).json() == {"count": 1}
    stranger, _ = register_patient(client, first_name="Zed", email="zed@pat.test", mobile="9876500009")
    client.post(f"{API}/me/notifications/read", headers=stranger, params={"id": inbox[0]["id"]})
    assert client.get(f"{API}/me/notifications/unread", headers=w["pat"]).json() == {"count": 1}
    assert client.post(f"{API}/me/notifications/read", headers=w["pat"]).status_code == 204
    assert client.get(f"{API}/me/notifications/unread", headers=w["pat"]).json() == {"count": 0}

    off = client.put(f"{API}/me/notification-preferences", headers=w["pat"], json={"email_enabled": False})
    assert off.status_code == 200
    assert [r["status"] for r in rows(db)] == ["cancelled"]
    status(client, w["pat"], a["id"], "cancelled", reason="Travelling")
    assert events(db) == ["booking_confirmed"] and events(db, "in_app") == ["booking_confirmed", "cancelled"]


def test_queue_updates_stay_in_the_app_and_no_show_is_opt_in(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    assert "checked_in" in events(db, "in_app") and "checked_in" not in events(db)
    db.execute(text("update appointments set status = 'confirmed', start_at = now() - interval '1 hour'"))
    db.commit()
    status(client, w["rec"], a["id"], "no_show")
    assert "no_show" not in events(db)
    on = {"clinic_id": w["c1"], "no_show_followup": True}
    assert client.put(f"{API}/notification-settings", headers=w["admin"], json=on).status_code == 200
    db.execute(text("update appointments set status = 'confirmed'"))
    db.commit()
    status(client, w["rec"], a["id"], "no_show")
    assert "no_show" in events(db)


def test_prescription_and_report_messages_name_no_medical_detail(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    rx = act(client, w, rx, "review")
    act(client, w, rx, "issue", version=rx["version"])
    doctor_upload(client, w, a, title="HIV screening")
    for event in ("prescription_ready", "report_ready"):
        (mail,) = rows(db, event=event)
        text_sent = mail["subject"] + mail["body"]
        assert not any(x in text_sent for x in ("Paracetamol", "HIV", "Rest and fluids"))


def test_clinical_messages_skip_the_parent_of_a_grown_child(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    make_adult_child(db, w)
    db.execute(text("update patients set email = null"))
    db.commit()
    before = len(rows(db, "in_app"))
    doctor_upload(client, w, a)
    assert rows(db, event="report_ready") == [] and len(rows(db, "in_app")) == before
    db.execute(text("update patients set email = 'grown@child.test'"))
    db.commit()
    doctor_upload(client, w, a, content=b"%PDF-1.4\n% another\n%%EOF")
    (mail,) = rows(db, event="report_ready")
    assert mail["destination"] == "grown@child.test" and mail["user_id"] is None
    assert rows(db, "in_app", "report_ready") == []


def test_follow_up_reminder_the_day_before_unless_already_booked(client, two_tenants, db):
    w, a, rx = drafted(client, two_tenants, db)
    rx = act(client, w, rx, "review")
    act(client, w, rx, "issue", version=rx["version"])
    noon = (datetime.now(UTC) + timedelta(days=5)).replace(hour=6, minute=30)  # 12:00 in Kolkata
    db.execute(text("alter table prescriptions disable trigger user"))
    db.execute(text("update prescriptions set follow_up_date = :d"), {"d": noon.date() + timedelta(days=1)})
    db.execute(text("alter table prescriptions enable trigger user"))
    db.commit()
    tick(db, Outbox(), noon.replace(hour=1))  # 06:30, too early
    assert rows(db, event="follow_up_due") == []
    tick(db, Outbox(), noon)
    tick(db, Outbox(), noon)
    assert len(rows(db, event="follow_up_due")) == 1


def test_payment_receipt(client, two_tenants, db):
    w, a = clinic_world(client, two_tenants, db)
    paid = pay(client, w, invoice(client, w, a), 500)
    (mail,) = rows(db, event="payment_receipt")
    assert "₹500.00" in mail["body"] and paid["payments"][0]["number"] in mail["body"]


def test_clinics_word_their_own_messages(client, two_tenants, db):
    w = world(client, two_tenants)
    url = f"{API}/notification-templates/booking_confirmed"
    mine = {
        "clinic_id": w["c1"],
        "subject": "See you soon",
        "body": "{patient}, see you on {when} at {clinic}.",
    }
    bad = {**mine, "body": "{patient} has {diagnosis} today."}
    assert client.put(url, headers=w["admin"], json=bad).json()["error"]["code"] == "unknown_placeholder"
    assert client.put(url, headers=w["rec"], json=mine).status_code == 403
    assert client.put(url, headers=two_tenants["b"]["admin"], json=mine).status_code == 404
    assert client.put(url, headers=w["admin"], json=mine).status_code == 204
    book(client, w["pat"], w, free_slots(client, w["pat"], w)[0])
    (mail,) = rows(db)
    assert mail["subject"] == "See you soon" and "see you on" in mail["body"]
    listing = client.get(
        f"{API}/notification-templates", headers=w["admin"], params={"clinic_id": w["c1"]}
    ).json()
    assert next(t for t in listing if t["event"] == "booking_confirmed")["custom"]
    assert client.delete(url, headers=w["admin"], params={"clinic_id": w["c1"]}).status_code == 204


def test_announcements_go_once_to_each_family(client, two_tenants, db):
    w, _, _ = booked(client, two_tenants)
    body = {
        "clinic_id": w["c1"],
        "subject": "Holiday",
        "body": "The clinic is closed on Friday.",
        "idempotency_key": "a" * 16,
    }
    url = f"{API}/announcements"
    assert client.post(url, headers=w["rec"], json=body).status_code == 403
    assert client.post(url, headers=two_tenants["b"]["admin"], json=body).status_code == 404
    first = client.post(url, headers=w["admin"], json=body).json()
    assert first == {"patients": 1, "messages": 2}
    assert client.post(url, headers=w["admin"], json=body).json()["messages"] == 0


def test_email_codes_go_over_smtp_when_it_is_configured(monkeypatch):
    box = Outbox()
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.test")
    monkeypatch.setattr(SmtpTransport, "send", lambda self, *args: box.send(*args))
    DefaultOtpSender().send("email", "a@b.test", "123456")
    DefaultOtpSender().send("mobile", "+919876500000", "123456")  # no SMS provider
    assert [m[0] for m in box.sent] == ["a@b.test"] and "123456" in box.sent[0][3]


def test_outside_development_a_text_code_is_refused_not_pretended(monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(AppError) as refused:
        DefaultOtpSender().send("mobile", "+919876500000", "123456")
    assert refused.value.code == "channel_unavailable"
