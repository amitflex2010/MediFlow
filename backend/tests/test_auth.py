from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.modules.identity.models import RefreshToken, User
from tests.conftest import PASSWORD, activate, login, make_tenant

API = "/api/v1"


def test_login_me_and_bad_credentials(client, platform):
    _, admin = make_tenant(client, platform, "alpha")
    me = client.get(f"{API}/auth/me", headers=admin).json()
    assert me["email"] == "owner@alpha.test" and "user:manage" in me["permissions"]
    bad = client.post(f"{API}/auth/login", json={"email": "owner@alpha.test", "password": "nope"})
    unknown = client.post(f"{API}/auth/login", json={"email": "x@alpha.test", "password": "nope"})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json()  # no user enumeration


def test_requires_token(client):
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_pending_user_cannot_login(client, platform):
    r = client.post(
        f"{API}/platform/tenants",
        headers=platform,
        json={"name": "Pend", "slug": "pend", "owner_email": "o@pend.test", "owner_name": "Owner"},
    )
    assert r.status_code == 201
    login_r = client.post(f"{API}/auth/login", json={"email": "o@pend.test", "password": PASSWORD})
    assert login_r.status_code == 401


def test_lockout_after_repeated_failures(client, platform, db):
    make_tenant(client, platform, "alpha")
    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": "owner@alpha.test", "password": "wrong"})
    r = client.post(f"{API}/auth/login", json={"email": "owner@alpha.test", "password": PASSWORD})
    assert r.status_code == 401  # locked even with the right password
    u = db.scalar(select(User).where(User.email == "owner@alpha.test"))
    u.locked_until = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert (
        client.post(f"{API}/auth/login", json={"email": "owner@alpha.test", "password": PASSWORD}).status_code
        == 200
    )


def test_refresh_rotation_and_replay_detection(client, platform, db):
    make_tenant(client, platform, "alpha")
    r = client.post(f"{API}/auth/login", json={"email": "owner@alpha.test", "password": PASSWORD})
    old = r.cookies.get("refresh_token")
    assert old
    r2 = client.post(f"{API}/auth/refresh")  # cookie sent automatically
    assert r2.status_code == 200
    new = r2.cookies.get("refresh_token")
    assert new and new != old
    # a racing request using the just-rotated token is refused without revoking the family
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old}).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": new}).status_code == 200
    new = client.cookies.get("refresh_token")
    # replaying a rotated-out token after the grace window revokes the whole family
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.revoked_at.is_not(None))
        .values(revoked_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    db.commit()
    replay = client.post(f"{API}/auth/refresh", json={"refresh_token": old})
    assert replay.status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": new}).status_code == 401


def test_logout_revokes_refresh(client, platform):
    make_tenant(client, platform, "alpha")
    r = client.post(f"{API}/auth/login", json={"email": "owner@alpha.test", "password": PASSWORD})
    tok = r.cookies.get("refresh_token")
    assert client.post(f"{API}/auth/logout", json={"refresh_token": tok}).status_code == 204
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": tok}).status_code == 401


def test_password_reset_flow(client, platform):
    make_tenant(client, platform, "alpha")
    ghost = client.post(f"{API}/auth/password-reset/request", json={"email": "no@one.test"})
    real = client.post(f"{API}/auth/password-reset/request", json={"email": "owner@alpha.test"})
    assert ghost.json()["message"] == real.json()["message"]
    token = real.json()["token"]
    weak = client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "password": "short1"})
    assert weak.status_code == 422
    new_pw = "An0ther-passw0rd"
    ok = client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "password": new_pw})
    assert ok.status_code == 204
    again = client.post(f"{API}/auth/password-reset/confirm", json={"token": token, "password": new_pw})
    assert again.status_code == 400  # single use
    login(client, "owner@alpha.test", new_pw)


def test_activation_token_single_use(client, platform):
    t = client.post(
        f"{API}/platform/tenants",
        headers=platform,
        json={"name": "Pend", "slug": "pend", "owner_email": "o@pend.test", "owner_name": "Owner"},
    ).json()
    activate(client, t["activation_token"])
    r = client.post(f"{API}/auth/activate", json={"token": t["activation_token"], "password": PASSWORD})
    assert r.status_code == 400


def test_password_reset_invalidates_existing_access_tokens(client, platform):
    _, admin = make_tenant(client, platform, "alpha")
    tok = client.post(f"{API}/auth/password-reset/request", json={"email": "owner@alpha.test"}).json()[
        "token"
    ]
    client.post(f"{API}/auth/password-reset/confirm", json={"token": tok, "password": "An0ther-passw0rd"})
    assert client.get(f"{API}/auth/me", headers=admin).status_code == 401
