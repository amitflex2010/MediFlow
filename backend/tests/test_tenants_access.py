from sqlalchemy import text

from app.db.session import engine
from tests.conftest import login, make_clinic, make_tenant, make_user

API = "/api/v1"


def test_platform_admin_manages_tenants_and_clinics(client, platform):
    t, _ = make_tenant(client, platform, "alpha")
    assert client.get(f"{API}/platform/tenants", headers=platform).json()[0]["slug"] == "alpha"
    r = client.post(
        f"{API}/platform/tenants/{t['id']}/clinics", headers=platform, json={"name": "Branch 1", "code": "b1"}
    )
    assert r.status_code == 201 and r.json()["code"] == "B1"
    upd = client.patch(f"{API}/platform/tenants/{t['id']}", headers=platform, json={"name": "Alpha Group"})
    assert upd.json()["name"] == "Alpha Group"
    dup = client.post(
        f"{API}/platform/tenants/{t['id']}/clinics", headers=platform, json={"name": "Dup", "code": "B1"}
    )
    assert dup.status_code == 409


def test_slug_and_email_conflicts(client, platform):
    make_tenant(client, platform, "alpha")
    r = client.post(
        f"{API}/platform/tenants",
        headers=platform,
        json={"name": "Xylo", "slug": "alpha", "owner_email": "z@z.test", "owner_name": "Zed"},
    )
    assert r.status_code == 409


def test_clinic_validation(client, two_tenants):
    h = two_tenants["a"]["admin"]
    bad_tz = client.post(
        f"{API}/clinics", headers=h, json={"name": "Clinic", "code": "C1", "timezone": "Mars/Base"}
    )
    assert bad_tz.status_code == 422
    bad_hours = client.post(
        f"{API}/clinics",
        headers=h,
        json={
            "name": "Clinic",
            "code": "C2",
            "operating_hours": {"mon": [{"open": "18:00", "close": "09:00"}]},
        },
    )
    assert bad_hours.status_code == 422
    ok = client.post(
        f"{API}/clinics",
        headers=h,
        json={
            "name": "Clinic",
            "code": "C3",
            "operating_hours": {"mon": [{"open": "09:00", "close": "17:00"}]},
        },
    )
    assert ok.status_code == 201


def test_clinic_admin_cannot_use_platform_api(client, two_tenants):
    h = two_tenants["a"]["admin"]
    assert client.get(f"{API}/platform/tenants", headers=h).status_code == 403
    assert client.post(f"{API}/platform/tenants", headers=h, json={}).status_code in (403, 422)


def test_super_admin_has_no_tenant_scope(client, platform):
    assert client.get(f"{API}/users", headers=platform).status_code == 403
    assert client.get(f"{API}/clinics", headers=platform).status_code == 403


def test_suspended_tenant_blocks_everything(client, platform, two_tenants):
    a = two_tenants["a"]
    r = client.patch(
        f"{API}/platform/tenants/{a['tenant']['id']}/status", headers=platform, json={"status": "suspended"}
    )
    assert r.status_code == 200
    assert client.get(f"{API}/clinics", headers=a["admin"]).status_code == 403  # existing token
    login_r = client.post(
        f"{API}/auth/login", json={"email": "owner@alpha.test", "password": "Str0ng-passw0rd"}
    )
    assert login_r.status_code == 403
    # other tenant unaffected; reactivation restores access
    assert client.get(f"{API}/clinics", headers=two_tenants["b"]["admin"]).status_code == 200
    client.patch(
        f"{API}/platform/tenants/{a['tenant']['id']}/status", headers=platform, json={"status": "active"}
    )
    assert client.get(f"{API}/clinics", headers=a["admin"]).status_code == 200


def test_suspended_user_blocked_immediately(client, two_tenants):
    a = two_tenants["a"]
    u, uh = make_user(client, a["admin"], "doc@alpha.test", "doctor", [a["clinic"]["id"]])
    assert client.get(f"{API}/clinics", headers=uh).status_code == 200
    r = client.patch(f"{API}/users/{u['id']}/status", headers=a["admin"], json={"status": "suspended"})
    assert r.status_code == 200
    assert client.get(f"{API}/clinics", headers=uh).status_code == 401
    assert (
        client.post(
            f"{API}/auth/login", json={"email": "doc@alpha.test", "password": "Str0ng-passw0rd"}
        ).status_code
        == 401
    )


def test_revoke_sessions_invalidates_access_token(client, two_tenants):
    a = two_tenants["a"]
    u, uh = make_user(client, a["admin"], "rec@alpha.test", "receptionist", [a["clinic"]["id"]])
    assert client.post(f"{API}/users/{u['id']}/revoke-sessions", headers=a["admin"]).status_code == 204
    assert client.get(f"{API}/auth/me", headers=uh).status_code == 401
    login(client, "rec@alpha.test")  # can sign in again


def test_role_rules(client, two_tenants):
    a = two_tenants["a"]
    no_clinic = client.post(
        f"{API}/users",
        headers=a["admin"],
        json={"email": "d@alpha.test", "full_name": "Doc", "role": "doctor", "clinic_ids": []},
    )
    assert no_clinic.status_code == 422
    bad_role = client.post(
        f"{API}/users",
        headers=a["admin"],
        json={"email": "d@alpha.test", "full_name": "Doc", "role": "super_admin"},
    )
    assert bad_role.status_code == 422
    cat = client.get(f"{API}/roles", headers=a["admin"]).json()
    assert "user:manage" in cat["roles"]["clinic_admin"] and "user:manage" not in cat["roles"]["receptionist"]


def test_non_admin_roles_cannot_manage(client, two_tenants):
    a = two_tenants["a"]
    _, rh = make_user(client, a["admin"], "rec@alpha.test", "receptionist", [a["clinic"]["id"]])
    assert client.get(f"{API}/users", headers=rh).status_code == 403
    assert client.post(f"{API}/clinics", headers=rh, json={"name": "Nope", "code": "NO"}).status_code == 403
    assert (
        client.patch(f"{API}/clinics/{a['clinic']['id']}", headers=rh, json={"name": "Hack"}).status_code
        == 403
    )
    assert client.get(f"{API}/audit-events", headers=rh).status_code == 403


def test_admin_cannot_change_own_status_or_roles(client, two_tenants):
    a = two_tenants["a"]
    me = client.get(f"{API}/auth/me", headers=a["admin"]).json()
    assert (
        client.patch(
            f"{API}/users/{me['id']}/status", headers=a["admin"], json={"status": "inactive"}
        ).status_code
        == 409
    )
    assert (
        client.put(
            f"{API}/users/{me['id']}/roles",
            headers=a["admin"],
            json=[{"role": "doctor", "clinic_ids": [a["clinic"]["id"]]}],
        ).status_code
        == 409
    )


def test_role_change_forces_reauth(client, two_tenants):
    a = two_tenants["a"]
    c2 = make_clinic(client, a["admin"], "A2")
    u, uh = make_user(client, a["admin"], "rec2@alpha.test", "receptionist", [a["clinic"]["id"]])
    r = client.put(
        f"{API}/users/{u['id']}/roles",
        headers=a["admin"],
        json=[{"role": "receptionist", "clinic_ids": [c2["id"]]}],
    )
    assert r.status_code == 200
    assert client.get(f"{API}/clinics", headers=uh).status_code == 401
    uh = login(client, "rec2@alpha.test")
    ids = [c["id"] for c in client.get(f"{API}/clinics", headers=uh).json()]
    assert ids == [c2["id"]]


def test_audit_trail_and_append_only(client, platform, two_tenants):
    a = two_tenants["a"]
    events = client.get(f"{API}/audit-events", headers=a["admin"]).json()
    actions = {e["action"] for e in events}
    assert {"clinic.create", "auth.login", "auth.activated"} <= actions
    assert all(e["tenant_id"] == a["tenant"]["id"] for e in events)  # tenant scoped
    all_events = client.get(f"{API}/audit-events", headers=platform).json()
    assert "tenant.create" in {e["action"] for e in all_events}
    with engine.begin() as c:
        try:
            c.execute(text("update audit_events set action='x'"))
            raised = False
        except Exception:
            raised = True
    assert raised
    with engine.begin() as c:
        try:
            c.execute(text("delete from audit_events"))
            raised = False
        except Exception:
            raised = True
    assert raised


def test_clinic_contact_can_be_cleared_and_other_fields_stay(client, two_tenants):
    a = two_tenants["a"]
    url = f"{API}/clinics/{a['clinic']['id']}"
    full = {"phone": "020 1234", "email": "desk@alpha.test", "address": {"city": "Pune", "line1": "1 Road"}}
    assert client.patch(url, headers=a["admin"], json=full).status_code == 200
    r = client.patch(url, headers=a["admin"], json={"phone": None, "email": None})
    assert r.status_code == 200, r.text
    assert (r.json()["phone"], r.json()["email"], r.json()["address"]["city"]) == (None, None, "Pune")


def test_overlapping_hours_are_refused_and_a_deactivated_clinic_can_come_back(client, two_tenants):
    a = two_tenants["a"]
    url = f"{API}/clinics/{a['clinic']['id']}"

    def hours(*periods):
        return {"operating_hours": {"mon": [{"open": o, "close": c} for o, c in periods]}}

    for bad in (hours(("09:00", "17:00"), ("09:00", "17:00")), hours(("12:00", "15:00"), ("09:00", "13:00"))):
        assert client.patch(url, headers=a["admin"], json=bad).status_code == 422
    touching = hours(("09:00", "13:00"), ("13:00", "17:00"))
    assert client.patch(url, headers=a["admin"], json=touching).status_code == 200

    assert client.patch(url, headers=a["admin"], json={"status": "inactive"}).status_code == 200
    listed = client.get(f"{API}/clinics", headers=a["admin"]).json()
    assert [c["status"] for c in listed if c["id"] == a["clinic"]["id"]] == ["inactive"]
    assert client.get(url, headers=a["admin"]).status_code == 200
    assert client.patch(url, headers=a["admin"], json={"status": "active"}).json()["status"] == "active"
