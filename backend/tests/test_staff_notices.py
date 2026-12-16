from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.modules.notifications.delivery import RETRY_MINUTES, tick
from tests.test_appointments import API
from tests.test_notifications import Outbox, booked, now, rows

KINDS = ("new_registrations", "daily_summary", "failed_alert")


def switch(client, w, who="admin", expect=200, **on):
    r = client.put(f"{API}/notification-settings", headers=w[who], json={"clinic_id": w["c1"], **on})
    assert r.status_code == expect, r.text
    return r.json()


def backdate(db, hours=2):
    """As if the switch was flipped `hours` ago, so what the test just did counts."""
    db.execute(
        text("update staff_notice_settings set covered_until = now() - make_interval(hours => :h)"),
        {"h": hours},
    )
    db.commit()


def staff_mail(db, kind):
    return rows(db, "email", f"staff_{kind}")


def test_switches_start_off_and_only_an_admin_flips_them(client, two_tenants, db):
    w, _, _ = booked(client, two_tenants)
    got = client.get(f"{API}/notification-settings?clinic_id={w['c1']}", headers=w["admin"]).json()
    assert got == {"no_show_followup": False, **dict.fromkeys(KINDS, False)}
    switch(client, w, "rec", 403, daily_summary=True)
    assert switch(client, w, daily_summary=True)["daily_summary"] is True
    after = switch(client, w, no_show_followup=True)  # leaves the others alone
    assert after["daily_summary"] and after["no_show_followup"] and not after["failed_alert"]
    tick(db, Outbox(), now(days=3))
    assert not staff_mail(db, "new_registrations")


def test_registrations_reach_admins_and_reception_once(client, two_tenants, db):
    w, _, _ = booked(client, two_tenants)
    switch(client, w, new_registrations=True)
    tick(db, Outbox(), now(hours=2))
    assert not staff_mail(db, "new_registrations")  # those before the switch are not reported
    backdate(db)
    tick(db, Outbox(), now(minutes=2))
    tick(db, Outbox(), now(hours=2))
    mail = staff_mail(db, "new_registrations")
    to = sorted(m["destination"] for m in mail)
    assert "rec@alpha.test" in to and len(to) == len(set(to)) == 2
    assert all(m["patient_id"] is None and "registrations: 1" in m["body"] for m in mail)
    inbox = client.get(f"{API}/me/notifications", headers=w["rec"])
    assert inbox.status_code == 200 and len(inbox.json()) == 1
    assert client.get(f"{API}/me/notifications", headers=w["pat"]).json()[0]["subject"].startswith("Appoint")
    log = client.get(f"{API}/notifications?clinic_id={w['c1']}", headers=w["admin"]).json()
    assert {r["patient_name"] for r in log if r["event"].startswith("staff_")} == {"Staff"}


def test_the_summary_goes_once_in_the_evening(client, two_tenants, db):
    w, a, _ = booked(client, two_tenants)
    switch(client, w, daily_summary=True)
    zone = ZoneInfo("Asia/Kolkata")
    day = datetime.fromisoformat(a["start_at"]).astimezone(zone).date()
    at = datetime.combine(day, time(20, 5), zone)
    tick(db, Outbox(), at - timedelta(hours=1))
    assert not staff_mail(db, "daily_summary")
    tick(db, Outbox(), at)
    tick(db, Outbox(), at + timedelta(hours=1))
    mail = staff_mail(db, "daily_summary")
    assert len(mail) == 2 and "Appointments today: 1" in mail[0]["body"]
    assert "Fever" not in mail[0]["body"]


def test_failed_patient_email_raises_one_alert_and_alerts_do_not_feed_themselves(client, two_tenants, db):
    w, _, _ = booked(client, two_tenants)
    switch(client, w, failed_alert=True)
    down, at = Outbox(fail=True), now()
    for wait in (0, *RETRY_MINUTES):  # until the booking email gives up
        at += timedelta(minutes=wait, seconds=1)
        tick(db, down, at)
    assert [m["status"] for m in rows(db, "email", "booking_confirmed")] == ["failed"]
    tick(db, down, at + timedelta(hours=1, minutes=5))
    mail = staff_mail(db, "failed_alert")
    assert len(mail) == 2 and all("delivered: 1" in m["body"] for m in mail)
    for wait in (0, *RETRY_MINUTES, 60, 120):  # the alerts themselves fail too
        at += timedelta(hours=2, minutes=wait)
        tick(db, down, at)
    assert len(staff_mail(db, "failed_alert")) == 2
