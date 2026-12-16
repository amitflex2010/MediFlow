from app.core import mail
from app.core.config import get_settings
from tests.conftest import register_patient

API = "/api/v1"
WALKIN = {
    "first_name": "Meera",
    "last_name": "Nair",
    "date_of_birth": "1985-11-02",
    "gender": "female",
    "mobile": "9811122233",
    "blood_group": "B+",
    "health_profile": {"known_allergies": "penicillin"},
}


def base(staffed):
    return f"{API}/clinics/{staffed['a']['clinic']['id']}/patients"


def create(client, staffed, who="rec", **over):
    return client.post(base(staffed), headers=staffed[who], json={**WALKIN, **over})


def test_receptionist_registers_walkin_and_gets_clinic_number(client, staffed):
    r = create(client, staffed)
    assert r.status_code == 201
    p = r.json()
    assert p["clinic_patient_number"] == "A1-000001" and p["patient_number"].startswith("MFP-")
    assert p["health_profile"] is None and p["blood_group"] is None  # receptionist: no health data
    second = create(client, staffed, first_name="Sunil", mobile="9811122244", date_of_birth="1970-01-01")
    assert second.json()["clinic_patient_number"] == "A1-000002"


def test_doctor_sees_health_profile_but_cannot_register(client, staffed):
    pid = create(client, staffed).json()["id"]
    got = client.get(f"{base(staffed)}/{pid}", headers=staffed["doc"]).json()
    assert got["blood_group"] == "B+" and got["health_profile"]["known_allergies"] == "penicillin"
    assert create(client, staffed, who="doc", first_name="Nope").status_code == 403


def test_search_by_name_number_mobile(client, staffed):
    p = create(client, staffed).json()
    h = staffed["rec"]
    for q in (
        "meer",
        "Nair",
        p["patient_number"],
        p["patient_number"].lower(),
        p["clinic_patient_number"],
        "9811122233",
        "+919811122233",
        "811122233",
    ):
        hits = client.get(base(staffed), headers=h, params={"q": q})
        assert [x["id"] for x in hits.json()] == [p["id"]], q
    assert client.get(base(staffed), headers=h, params={"q": "2233"}).json() == []  # too short
    assert client.get(base(staffed), headers=h, params={"q": "ab"}).status_code == 422
    hit = client.get(base(staffed), headers=h, params={"q": "meera"}).json()[0]
    assert hit["mobile_masked"].endswith("2233") and "98111" not in hit["mobile_masked"]
    assert set(hit) == {
        "id",
        "patient_number",
        "clinic_patient_number",
        "name",
        "gender",
        "age",
        "mobile_masked",
    }
    short = client.get(base(staffed), headers=h, params={"q": "2233"})
    assert short.json() == []  # short digit strings never match phone numbers
    assert client.get(base(staffed), headers=h, params={"q": "ab"}).status_code == 422
    assert client.get(base(staffed), headers=h, params={"q": "%%%"}).json() == []  # wildcards are literal
    assert client.get(base(staffed), headers=h, params={"q": "zzzz"}).json() == []


def test_search_is_limited_to_clinic_and_tenant(client, staffed):
    b = staffed["b"]
    create(client, staffed)
    # same person registered at tenant B's clinic is invisible to A's staff and vice versa
    client.post(
        f"{API}/clinics/{b['clinic']['id']}/patients",
        headers=b["admin"],
        json={**WALKIN, "first_name": "Bela", "mobile": "9000011111", "date_of_birth": "1999-09-09"},
    )
    mine = client.get(base(staffed), headers=staffed["rec"], params={"q": "Bela"}).json()
    assert mine == []
    theirs = client.get(
        f"{API}/clinics/{b['clinic']['id']}/patients", headers=b["admin"], params={"q": "Meera"}
    ).json()
    assert theirs == []
    # other tenant's clinic id: indistinguishable from nonexistent
    cross = client.get(
        f"{API}/clinics/{b['clinic']['id']}/patients", headers=staffed["rec"], params={"q": "Bela"}
    )
    assert cross.status_code == 404


def test_clinic_scoped_staff_cannot_use_other_clinic_in_same_tenant(client, staffed):
    a2 = staffed["a2"]
    r = client.get(f"{API}/clinics/{a2['id']}/patients", headers=staffed["rec"], params={"q": "Meera"})
    assert r.status_code == 404
    assert (
        client.post(f"{API}/clinics/{a2['id']}/patients", headers=staffed["rec"], json=WALKIN).status_code
        == 404
    )
    # tenant-wide admin can
    assert (
        client.post(
            f"{API}/clinics/{a2['id']}/patients", headers=staffed["a"]["admin"], json=WALKIN
        ).status_code
        == 201
    )


def test_patient_not_registered_at_clinic_is_not_readable(client, staffed):
    _, prof = register_patient(client)
    r = client.get(f"{base(staffed)}/{prof['id']}", headers=staffed["rec"])
    assert r.status_code == 404


def test_duplicate_blocked_with_masked_candidates(client, staffed):
    create(client, staffed)
    dup = create(client, staffed, first_name="meera")  # same mobile + dob + first name
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_patient"
    cand = dup.json()["error"]["details"][0]
    assert cand["name_masked"] == "M**** N***" and cand["birth_year"] == 1985
    assert cand["mobile_masked"].endswith("2233") and "98111" not in str(cand)
    # even `confirm_distinct` cannot override a strong match
    assert create(client, staffed, confirm_distinct=True).status_code == 409


def test_ambiguous_match_requires_confirmation(client, staffed):
    create(client, staffed)
    amb = create(client, staffed, mobile="9000099999")  # same name + dob, other phone
    assert amb.status_code == 409 and amb.json()["error"]["code"] == "possible_duplicate"
    ok = create(client, staffed, mobile="9000099999", confirm_distinct=True)
    assert ok.status_code == 201


def test_lookup_and_register_existing_patient(client, staffed):
    h, prof = register_patient(client)  # global patient, not registered anywhere
    rec = staffed["rec"]
    url = f"{base(staffed)}/lookup"
    assert (
        client.post(url, headers=rec, json={"mobile": "9876543210"}).status_code == 422
    )  # not enough identifiers
    assert client.post(url, headers=rec, json={}).status_code == 422
    miss = client.post(url, headers=rec, json={"patient_number": "MFP-NOPE0000"}).json()
    assert miss == []
    m = client.post(url, headers=rec, json={"patient_number": prof["patient_number"]}).json()
    assert len(m) == 1 and m[0]["patient_id"] == prof["id"]
    assert m[0]["name_masked"] == "A*** V****" and m[0]["birth_year"] == 1990 and "9876" not in str(m[0])
    by_mobile = client.post(
        url, headers=rec, json={"mobile": "9876543210", "date_of_birth": "1990-05-14"}
    ).json()
    assert by_mobile[0]["patient_id"] == prof["id"]
    reg = client.post(f"{base(staffed)}/register-existing", headers=rec, json={"patient_id": prof["id"]})
    assert reg.status_code == 201 and reg.json()["patient_number"] == prof["patient_number"]
    again = client.post(f"{base(staffed)}/register-existing", headers=rec, json={"patient_id": prof["id"]})
    assert again.status_code == 200  # idempotent
    assert client.get(base(staffed), headers=rec, params={"q": "Asha"}).json()[0]["id"] == prof["id"]


def test_doctor_cannot_lookup_or_register_existing(client, staffed):
    _, prof = register_patient(client)
    d = staffed["doc"]
    assert (
        client.post(
            f"{base(staffed)}/lookup", headers=d, json={"patient_number": prof["patient_number"]}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{base(staffed)}/register-existing", headers=d, json={"patient_id": prof["id"]}
        ).status_code
        == 403
    )


def test_staff_update_limited_to_contact_details(client, staffed):
    p = create(client, staffed).json()
    r = client.patch(
        f"{base(staffed)}/{p['id']}",
        headers=staffed["rec"],
        json={
            "address": {"line1": "5 Park St", "city": "Kochi"},
            "first_name": "Hacked",
            "date_of_birth": "2000-01-01",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["address"]["city"] == "Kochi"
    assert body["first_name"] == "Meera" and body["date_of_birth"] == "1985-11-02"  # identity untouched
    assert (
        client.patch(
            f"{base(staffed)}/{p['id']}", headers=staffed["doc"], json={"email": "x@y.test"}
        ).status_code
        == 403
    )


def test_sensitive_access_is_audited(client, staffed):
    p = create(client, staffed).json()
    client.get(f"{base(staffed)}/{p['id']}", headers=staffed["rec"])
    client.post(
        f"{base(staffed)}/lookup", headers=staffed["rec"], json={"patient_number": p["patient_number"]}
    )
    events = client.get(f"{API}/audit-events", headers=staffed["a"]["admin"], params={"limit": 200}).json()
    actions = {e["action"] for e in events}
    assert {"patient.staff_create", "patient.clinic_register", "patient.view", "patient.lookup"} <= actions
    # tenant B cannot see tenant A's patient audit trail
    b_events = client.get(f"{API}/audit-events", headers=staffed["b"]["admin"]).json()
    assert not any(e["action"].startswith("patient.") for e in b_events)


def test_shared_identity_across_tenants_keeps_registrations_separate(client, staffed):
    b = staffed["b"]
    h, prof = register_patient(client)
    for c in (staffed["a"]["clinic"], b["clinic"]):
        client.post(
            f"{API}/me/patients/{prof['id']}/clinic-registrations", headers=h, json={"clinic_id": c["id"]}
        )
    # tenant A staff see them in A only; tenant B admin sees them in B only
    assert len(client.get(base(staffed), headers=staffed["rec"], params={"q": "Asha"}).json()) == 1
    assert (
        len(
            client.get(
                f"{API}/clinics/{b['clinic']['id']}/patients", headers=b["admin"], params={"q": "Asha"}
            ).json()
        )
        == 1
    )
    ra = client.get(f"{base(staffed)}/{prof['id']}", headers=staffed["rec"]).json()
    rb = client.get(f"{API}/clinics/{b['clinic']['id']}/patients/{prof['id']}", headers=b["admin"]).json()
    assert ra["patient_number"] == rb["patient_number"]  # one global identity
    assert ra["clinic_patient_number"] == "A1-000001" and rb["clinic_patient_number"] == "B1-000001"


def test_staff_can_set_and_then_remove_contact_details(client, staffed):
    url = f"{base(staffed)}/{create(client, staffed).json()['id']}"
    full = {"email": "meera@pat.test", "emergency_contact": {"name": "Ravi", "mobile": "9811100000"}}
    r = client.patch(url, headers=staffed["rec"], json=full)
    assert r.status_code == 200, r.text
    assert r.json()["emergency_contact"]["mobile"] == "+919811100000"
    r = client.patch(url, headers=staffed["rec"], json={"email": None, "mobile": None})
    assert (r.json()["email"], r.json()["mobile"], r.json()["emergency_contact"]["name"]) == (
        None,
        None,
        "Ravi",
    )


def invitable(client, staffed, monkeypatch, **over):
    """A desk-registered adult whose email is verified, plus the activation tokens that get mailed."""
    sent: list[str] = []
    monkeypatch.setattr(mail, "invite", lambda to, token: sent.append(token))
    pid = create(client, staffed, **{"email": "meera@pat.test", **over}).json()["id"]
    url = f"{base(staffed)}/{pid}"
    code = client.post(f"{url}/verify/request", headers=staffed["rec"], json={"channel": "email"}).json()
    confirm = {"channel": "email", "code": code["dev_code"]}
    r = client.post(f"{url}/verify/confirm", headers=staffed["rec"], json=confirm)
    assert r.status_code == 200, r.text
    return url, sent


def activate(client, token):
    return client.post(f"{API}/auth/activate", json={"token": token, "password": "Patient-pass-123"})


def test_invited_patient_sets_a_password_and_sees_their_own_record(client, staffed, monkeypatch):
    url, sent = invitable(client, staffed, monkeypatch)
    r = client.post(f"{url}/invite", headers=staffed["rec"])
    assert r.status_code == 200, r.text
    assert r.json()["login"] == "invited" and sent[0] not in r.text  # the desk never sees the link
    client.post(f"{url}/invite", headers=staffed["rec"])  # sent again: only the newest link works
    assert activate(client, sent[0]).status_code == 400
    assert activate(client, sent[1]).status_code == 204
    login = client.post(f"{API}/auth/login", json={"email": "meera@pat.test", "password": "Patient-pass-123"})
    head = {"Authorization": f"Bearer {login.json()['access_token']}"}
    mine = client.get(f"{API}/me/patients", headers=head).json()
    assert [m["id"] for m in mine] == [url.rsplit("/", 1)[1]]
    assert client.get(url, headers=staffed["rec"]).json()["login"] == "active"
    assert client.post(f"{url}/invite", headers=staffed["rec"]).status_code == 409


def test_correcting_the_email_cancels_an_unused_invitation(client, staffed, monkeypatch):
    url, sent = invitable(client, staffed, monkeypatch)
    client.post(f"{url}/invite", headers=staffed["rec"])
    r = client.patch(url, headers=staffed["rec"], json={"email": "right@pat.test"})
    assert (r.json()["login"], r.json()["email_verified"]) == ("none", False)
    assert activate(client, sent[0]).status_code == 400
    assert client.post(f"{url}/invite", headers=staffed["rec"]).status_code == 422
    register_patient(client, email="meera@pat.test")  # the old address is free for its real owner


def test_who_cannot_be_invited(client, staffed, monkeypatch):
    plain = create(client, staffed, email="unverified@pat.test").json()
    r = client.post(f"{base(staffed)}/{plain['id']}/invite", headers=staffed["rec"])
    assert r.json()["error"]["code"] == "email_not_verified"
    child, _ = invitable(
        client,
        staffed,
        monkeypatch,
        first_name="Tara",
        mobile="9811122255",
        date_of_birth="2018-05-01",
        email="tara@pat.test",
    )
    assert client.post(f"{child}/invite", headers=staffed["rec"]).json()["error"]["code"] == "minor_patient"
    assert client.post(f"{child}/invite", headers=staffed["doc"]).status_code == 403


def test_too_many_invitations_leave_the_last_link_working(client, staffed, monkeypatch):
    url, sent = invitable(client, staffed, monkeypatch)
    monkeypatch.setattr(get_settings(), "rate_limit_factor", 1)
    codes = [client.post(f"{url}/invite", headers=staffed["rec"]).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert activate(client, sent[-1]).status_code == 204
