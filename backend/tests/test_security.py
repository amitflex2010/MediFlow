import pytest
from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.modules.notifications.delivery import SmtpTransport
from tests.conftest import PASSWORD, make_user, register_patient

API = "/api/v1"


@pytest.fixture
def mailbox(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.test")
    monkeypatch.setattr(
        SmtpTransport, "send", lambda self, to, frm, subject, body, mid: sent.append((to, subject, body))
    )
    return sent


def token_in(body: str) -> str:
    return body.split("?token=")[1].split()[0]


def test_an_invited_person_gets_a_link_that_works_and_can_ask_again(client, two_tenants, mailbox):
    r = client.post(
        f"{API}/users",
        headers=two_tenants["a"]["admin"],
        json={
            "email": "new@alpha.test",
            "full_name": "New Person",
            "role": "receptionist",
            "clinic_ids": [two_tenants["a"]["clinic"]["id"]],
        },
    )
    assert r.status_code == 201, r.text
    to, _, body = mailbox[-1]
    assert to == "new@alpha.test" and "/activate?token=" in body
    again = client.post(f"{API}/auth/password-reset/request", json={"email": "new@alpha.test"})
    assert again.status_code == 200 and again.json()["token"] is None
    assert "/activate?token=" in mailbox[-1][2]
    done = client.post(f"{API}/auth/activate", json={"token": token_in(mailbox[-1][2]), "password": PASSWORD})
    assert done.status_code == 204, done.text
    client.post(f"{API}/auth/password-reset/request", json={"email": "new@alpha.test"})
    assert "/reset-password?token=" in mailbox[-1][2]
    before = len(mailbox)
    client.post(f"{API}/auth/password-reset/request", json={"email": "nobody@alpha.test"})
    assert len(mailbox) == before


def test_a_mail_failure_does_not_fail_the_invitation(client, two_tenants, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.test")

    def down(*a):
        raise ConnectionError("down")

    monkeypatch.setattr(SmtpTransport, "send", down)
    make_user(
        client, two_tenants["a"]["admin"], "x@alpha.test", "receptionist", [two_tenants["a"]["clinic"]["id"]]
    )


def test_repeated_attempts_from_one_address_are_refused(client, two_tenants, db, monkeypatch):
    db.execute(text("delete from rate_hits"))  # setting up the organisations signed in too
    db.commit()
    monkeypatch.setattr(get_settings(), "rate_limit_factor", 1)
    wrong = {"email": "nobody@alpha.test", "password": "Wrong-passw0rd"}
    codes = [client.post(f"{API}/auth/login", json=wrong).status_code for _ in range(31)]
    assert codes[:30] == [401] * 30 and codes[30] == 429
    reset = {"email": "someone@alpha.test"}
    codes = [client.post(f"{API}/auth/password-reset/request", json=reset).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_answers_carry_the_security_headers(client):
    headers, _ = register_patient(client)
    r = client.get(f"{API}/me/patients", headers=headers)
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_unsafe_settings_are_refused_outside_development():
    safe = {
        "environment": "production",
        "jwt_secret": "x" * 40,
        "database_url": "postgresql+psycopg://mediflow:Long-random-one@db/mediflow",
        "cookie_secure": True,
        "app_url": "https://clinic.example.com",
        "smtp_host": "smtp.example.com",
    }
    Settings(_env_file=None, **safe)
    for unsafe in (
        {"jwt_secret": "dev-only-change-me-dev-only-change-me"},
        {"database_url": "postgresql+psycopg://mediflow:mediflow@db/mediflow"},
        {"cookie_secure": False},
        {"app_url": "http://clinic.example.com"},
        {"smtp_host": ""},
    ):
        with pytest.raises(ValueError):
            Settings(_env_file=None, **{**safe, **unsafe})
