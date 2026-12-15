import uuid

from tests.conftest import make_clinic, make_user

API = "/api/v1"


def test_cannot_read_or_change_other_tenants_clinic(client, two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    cid = b["clinic"]["id"]
    assert client.get(f"{API}/clinics/{cid}", headers=a["admin"]).status_code == 404
    assert client.patch(f"{API}/clinics/{cid}", headers=a["admin"], json={"name": "Pwned"}).status_code == 404
    listed = [c["id"] for c in client.get(f"{API}/clinics", headers=a["admin"]).json()]
    assert cid not in listed and a["clinic"]["id"] in listed
    # 404 for a nonexistent id looks identical (no existence leak)
    ghost = client.get(f"{API}/clinics/{uuid.uuid4()}", headers=a["admin"])
    assert ghost.status_code == 404 and ghost.json()["error"]["message"] == "Clinic not found"
    assert client.get(f"{API}/clinics/{cid}", headers=b["admin"]).json()["name"] == "Main Clinic"


def test_cannot_touch_other_tenants_users(client, two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    ub, _ = make_user(client, b["admin"], "doc@bravo.test", "doctor", [b["clinic"]["id"]])
    uid = ub["id"]
    assert client.get(f"{API}/users/{uid}", headers=a["admin"]).status_code == 404
    assert (
        client.patch(
            f"{API}/users/{uid}/status", headers=a["admin"], json={"status": "suspended"}
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"{API}/users/{uid}/roles", headers=a["admin"], json=[{"role": "clinic_admin", "clinic_ids": []}]
        ).status_code
        == 404
    )
    assert client.post(f"{API}/users/{uid}/revoke-sessions", headers=a["admin"]).status_code == 404
    assert uid not in [u["id"] for u in client.get(f"{API}/users", headers=a["admin"]).json()]


def test_cannot_assign_other_tenants_clinic(client, two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    r = client.post(
        f"{API}/users",
        headers=a["admin"],
        json={
            "email": "x@alpha.test",
            "full_name": "X Y",
            "role": "doctor",
            "clinic_ids": [b["clinic"]["id"]],
        },
    )
    assert r.status_code == 404


def test_same_email_cannot_exist_in_two_tenants(client, two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    make_user(client, a["admin"], "shared@x.test", "receptionist", [a["clinic"]["id"]])
    r = client.post(
        f"{API}/users",
        headers=b["admin"],
        json={
            "email": "SHARED@x.test",
            "full_name": "Dup",
            "role": "receptionist",
            "clinic_ids": [b["clinic"]["id"]],
        },
    )
    assert r.status_code == 409


def test_clinic_scoped_staff_only_see_their_clinics(client, two_tenants):
    a = two_tenants["a"]
    c2 = make_clinic(client, a["admin"], "A2")
    _, dh = make_user(client, a["admin"], "doc@alpha.test", "doctor", [a["clinic"]["id"]])
    ids = [c["id"] for c in client.get(f"{API}/clinics", headers=dh).json()]
    assert ids == [a["clinic"]["id"]]
    assert client.get(f"{API}/clinics/{c2['id']}", headers=dh).status_code == 404


def test_clinic_scoped_admin_cannot_manage_users_or_other_clinics(client, two_tenants):
    a = two_tenants["a"]
    c2 = make_clinic(client, a["admin"], "A2")
    _, ch = make_user(client, a["admin"], "ca@alpha.test", "clinic_admin", [a["clinic"]["id"]])
    assert (
        client.patch(f"{API}/clinics/{a['clinic']['id']}", headers=ch, json={"name": "Renamed"}).status_code
        == 200
    )
    assert client.patch(f"{API}/clinics/{c2['id']}", headers=ch, json={"name": "No"}).status_code == 404
    assert client.get(f"{API}/users", headers=ch).status_code == 403
    assert client.post(f"{API}/clinics", headers=ch, json={"name": "New", "code": "NEW"}).status_code == 403
