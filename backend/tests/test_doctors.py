from tests.conftest import (
    PDF,
    PNG,
    activate,
    doctor_payload,
    login,
    make_clinic,
    make_doctor,
    make_user,
    spec_id,
)

API = "/api/v1"


def admin(staffed):
    return staffed["a"]["admin"]


def cid(staffed):
    return staffed["a"]["clinic"]["id"]


def test_create_doctor_with_clinics_specializations_and_login(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    card = spec_id(client, admin(staffed))
    d, dh = make_doctor(client, admin(staffed), [a1, a2], [card])
    assert d["verification_status"] == "unverified" and d["specializations"][0]["is_primary"]
    assert {c["clinic_id"] for c in d["clinics"]} == {a1, a2}
    mine = client.get(f"{API}/clinics", headers=dh).json()
    assert {c["id"] for c in mine} == {a1, a2}  # access derived from associations
    me = client.get(f"{API}/auth/me", headers=dh).json()
    assert "doctor:self" in me["permissions"] and "doctor:manage" not in me["permissions"]


def test_doctor_clinic_settings_are_independent(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    d, _ = make_doctor(client, admin(staffed), [a1, a2])
    r = client.put(
        f"{API}/doctors/{d['id']}/clinics/{a2}",
        headers=admin(staffed),
        json={
            "consultation_fee": "900",
            "follow_up_fee": "0",
            "follow_up_days": 14,
            "consultation_types": ["in_person", "teleconsultation"],
            "slot_duration_minutes": 30,
            "requires_approval": True,
        },
    )
    assert r.status_code == 200
    by = {c["clinic_id"]: c for c in r.json()["clinics"]}
    assert by[a1]["consultation_fee"] == "500.00" and by[a1]["slot_duration_minutes"] == 15
    assert by[a2]["consultation_fee"] == "900.00" and by[a2]["slot_duration_minutes"] == 30
    assert by[a2]["requires_approval"] is True and by[a2]["consultation_types"] == [
        "in_person",
        "teleconsultation",
    ]
    for bad in (
        {"consultation_fee": "-5"},
        {"slot_duration_minutes": 1},
        {"consultation_types": []},
        {"consultation_types": ["carrier_pigeon"]},
        {"follow_up_days": 999},
    ):
        assert (
            client.put(f"{API}/doctors/{d['id']}/clinics/{a2}", headers=admin(staffed), json=bad).status_code
            == 422
        )


def test_inactive_association_removes_clinic_access(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    d, dh = make_doctor(client, admin(staffed), [a1, a2])
    cfg = {"status": "inactive", "consultation_fee": "500"}
    assert (
        client.put(f"{API}/doctors/{d['id']}/clinics/{a2}", headers=admin(staffed), json=cfg).status_code
        == 200
    )
    assert client.get(f"{API}/clinics/{a2}", headers=dh).status_code == 404  # takes effect immediately
    assert client.get(f"{API}/clinics/{a1}", headers=dh).status_code == 200
    assert client.get(f"{API}/clinics/{a2}/patients", headers=dh, params={"q": "abc"}).status_code == 404
    cfg["status"] = "active"
    client.put(f"{API}/doctors/{d['id']}/clinics/{a2}", headers=admin(staffed), json=cfg)
    assert client.get(f"{API}/clinics/{a2}", headers=dh).status_code == 200


def test_doctor_cannot_reach_unassociated_clinic(client, staffed):
    d, dh = make_doctor(client, admin(staffed), [cid(staffed)])
    assert client.get(f"{API}/clinics/{staffed['a2']['id']}", headers=dh).status_code == 404
    assert client.get(f"{API}/clinics/{staffed['b']['clinic']['id']}", headers=dh).status_code == 404
    # nor can they edit their own associations or fees
    r = client.put(
        f"{API}/doctors/{d['id']}/clinics/{cid(staffed)}", headers=dh, json={"consultation_fee": "9999"}
    )
    assert r.status_code == 403


def test_views_differ_by_role(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    d, dh = make_doctor(client, admin(staffed), [a1, a2])
    rec = staffed["rec"]  # receptionist at A1 only
    pub = client.get(f"{API}/doctors/{d['id']}", headers=rec).json()
    assert "registration" not in pub and "email" not in pub and "verification_status" not in pub
    assert [c["clinic_id"] for c in pub["clinics"]] == [a1]  # other clinic's fees hidden
    adm = client.get(f"{API}/doctors/{d['id']}", headers=admin(staffed)).json()
    assert adm["registration"]["number"] == "MMC-12345" and adm["email"] == "dr.rao@alpha.test"
    own = client.get(f"{API}/me/doctor-profile", headers=dh).json()
    assert own["registration"]["number"] == "MMC-12345"
    # a colleague doctor sees only the public view
    _, other = make_doctor(
        client,
        admin(staffed),
        [a1],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9"},
    )
    assert "registration" not in client.get(f"{API}/doctors/{d['id']}", headers=other).json()


def test_doctor_only_visible_in_shared_clinics(client, staffed):
    only_a2, _ = make_doctor(client, admin(staffed), [staffed["a2"]["id"]])
    rec = staffed["rec"]  # only at A1
    assert client.get(f"{API}/doctors/{only_a2['id']}", headers=rec).status_code == 404
    assert only_a2["id"] not in [x["id"] for x in client.get(f"{API}/doctors", headers=rec).json()]
    assert only_a2["id"] in [x["id"] for x in client.get(f"{API}/doctors", headers=admin(staffed)).json()]


def test_search_and_filter_doctors(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    card = spec_id(client, admin(staffed), "Cardiology")
    gm = spec_id(client, admin(staffed), "General Medicine")
    d1, _ = make_doctor(client, admin(staffed), [a1], [card])
    d2, _ = make_doctor(
        client,
        admin(staffed),
        [a2],
        [gm],
        email="dr.sen@alpha.test",
        full_name="Dr Mira Sen",
        registration={"council": "MMC", "number": "MMC-77"},
    )
    h = admin(staffed)
    ids = lambda **p: [x["id"] for x in client.get(f"{API}/doctors", headers=h, params=p).json()]  # noqa: E731
    assert {d1["id"], d2["id"]} <= set(ids())  # plus the fixture doctor
    assert ids(specialization_id=card) == [d1["id"]]
    assert ids(clinic_id=a2) == [d2["id"]]
    assert d1["id"] in ids(clinic_id=a1)
    assert ids(q="mira") == [d2["id"]]
    assert ids(q="%") == []
    assert ids(verified="true") == []
    assert {d1["id"], d2["id"]} <= set(ids(verified="false"))


def test_verification_workflow(client, staffed):
    a1 = cid(staffed)
    d, dh = make_doctor(client, admin(staffed), [a1])
    base = f"{API}/doctors/{d['id']}"
    # a doctor cannot verify themselves
    assert client.post(f"{base}/verification", headers=dh, json={"status": "verified"}).status_code == 403
    assert (
        client.post(f"{base}/verification", headers=staffed["rec"], json={"status": "verified"}).status_code
        == 403
    )
    sub = client.post(f"{API}/me/doctor-profile/submit-verification", headers=dh)
    assert sub.json()["verification_status"] == "pending"
    ok = client.post(
        f"{base}/verification", headers=admin(staffed), json={"status": "verified", "notes": "Checked"}
    )
    assert ok.json()["verification_status"] == "verified" and ok.json()["verified_at"]
    assert client.get(f"{base}", headers=staffed["rec"]).json()["verified"] is True
    # changing credentials voids the verification
    ch = client.patch(base, headers=dh, json={"registration": {"council": "MMC", "number": "MMC-NEW"}})
    assert ch.json()["verification_status"] == "unverified"
    assert client.get(f"{base}", headers=staffed["rec"]).json()["verified"] is False


def test_cannot_verify_without_registration(client, staffed):
    d, _ = make_doctor(client, admin(staffed), [cid(staffed)], registration=None)
    r = client.post(
        f"{API}/doctors/{d['id']}/verification", headers=admin(staffed), json={"status": "verified"}
    )
    assert r.status_code == 422


def test_registration_number_uniqueness_is_per_tenant(client, staffed):
    a1, b1 = cid(staffed), staffed["b"]["clinic"]["id"]
    make_doctor(client, admin(staffed), [a1])
    dup = client.post(
        f"{API}/doctors", headers=admin(staffed), json=doctor_payload([a1], email="other@alpha.test")
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "registration_in_use"
    ok = client.post(
        f"{API}/doctors", headers=staffed["b"]["admin"], json=doctor_payload([b1], email="dr@bravo.test")
    )
    assert ok.status_code == 201


def test_cross_tenant_isolation(client, staffed):
    a1, b1 = cid(staffed), staffed["b"]["clinic"]["id"]
    d, _ = make_doctor(client, admin(staffed), [a1])
    bh = staffed["b"]["admin"]
    assert client.get(f"{API}/doctors/{d['id']}", headers=bh).status_code == 404
    assert client.patch(f"{API}/doctors/{d['id']}", headers=bh, json={"bio": "x"}).status_code == 404
    assert client.put(f"{API}/doctors/{d['id']}/clinics/{b1}", headers=bh, json={}).status_code == 404
    assert (
        client.post(
            f"{API}/doctors/{d['id']}/verification", headers=bh, json={"status": "verified"}
        ).status_code
        == 404
    )
    assert client.get(f"{API}/doctors", headers=bh).json() == []
    # tenant A's admin cannot attach a doctor to tenant B's clinic
    r = client.post(f"{API}/doctors", headers=admin(staffed), json=doctor_payload([b1], email="x@alpha.test"))
    assert r.status_code == 404
    r = client.put(f"{API}/doctors/{d['id']}/clinics/{b1}", headers=admin(staffed), json={})
    assert r.status_code == 404


def test_only_tenant_wide_admins_manage_doctors(client, staffed):
    a1 = cid(staffed)
    _, scoped = make_user(client, admin(staffed), "ca@alpha.test", "clinic_admin", [a1])
    assert client.post(f"{API}/doctors", headers=scoped, json=doctor_payload([a1])).status_code == 403
    assert client.post(f"{API}/doctors", headers=staffed["rec"], json=doctor_payload([a1])).status_code == 403
    assert client.post(f"{API}/doctors", headers=staffed["doc"], json=doctor_payload([a1])).status_code == 403


def test_specialization_catalogue(client, staffed, platform):
    h, bh = admin(staffed), staffed["b"]["admin"]
    names = [s["name"] for s in client.get(f"{API}/specializations", headers=h).json()]
    assert "Cardiology" in names
    mine = client.post(f"{API}/specializations", headers=h, json={"name": "Sports Medicine"})
    assert mine.status_code == 201 and mine.json()["tenant_id"]
    assert (
        client.post(f"{API}/specializations", headers=h, json={"name": "sports medicine"}).status_code == 409
    )
    assert "Sports Medicine" in [s["name"] for s in client.get(f"{API}/specializations", headers=h).json()]
    assert "Sports Medicine" not in [
        s["name"] for s in client.get(f"{API}/specializations", headers=bh).json()
    ]
    # tenants cannot edit the platform catalogue or another tenant's entries
    card = spec_id(client, h)
    assert (
        client.patch(f"{API}/specializations/{card}", headers=h, json={"name": "Hacked"}).status_code == 404
    )
    assert (
        client.patch(
            f"{API}/specializations/{mine.json()['id']}", headers=bh, json={"name": "Xx"}
        ).status_code
        == 404
    )
    # sub-specialisations: one level only
    sub = client.post(
        f"{API}/specializations", headers=h, json={"name": "Knee Care", "parent_id": mine.json()["id"]}
    )
    assert sub.status_code == 201
    deep = client.post(
        f"{API}/specializations", headers=h, json={"name": "Too Deep", "parent_id": sub.json()["id"]}
    )
    assert deep.status_code == 422
    # the platform admin manages the global list; tenant admins cannot
    assert client.post(f"{API}/platform/specializations", headers=h, json={"name": "Nope"}).status_code == 403
    g = client.post(f"{API}/platform/specializations", headers=platform, json={"name": "Geriatrics"})
    assert g.status_code == 201 and g.json()["tenant_id"] is None
    assert "Geriatrics" in [s["name"] for s in client.get(f"{API}/specializations", headers=bh).json()]
    assert client.get(f"{API}/specializations", headers=staffed["rec"]).status_code == 200


def test_primary_specialization_rules(client, staffed):
    a1 = cid(staffed)
    card, gm = (
        spec_id(client, admin(staffed), "Cardiology"),
        spec_id(client, admin(staffed), "General Medicine"),
    )
    d, _ = make_doctor(client, admin(staffed), [a1], [card])
    url = f"{API}/doctors/{d['id']}/specializations"
    two = client.put(
        url,
        headers=admin(staffed),
        json=[{"specialization_id": card, "is_primary": True}, {"specialization_id": gm, "is_primary": True}],
    )
    assert two.status_code == 422
    ok = client.put(
        url, headers=admin(staffed), json=[{"specialization_id": card}, {"specialization_id": gm}]
    )
    assert [s["is_primary"] for s in ok.json()["specializations"]] == [True, False]
    assert (
        client.put(
            url, headers=admin(staffed), json=[{"specialization_id": card}, {"specialization_id": card}]
        ).status_code
        == 422
    )


def test_departments(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    h = admin(staffed)
    dept = client.post(f"{API}/clinics/{a1}/departments", headers=h, json={"name": "Cardiology OPD"})
    assert dept.status_code == 201
    assert (
        client.post(f"{API}/clinics/{a1}/departments", headers=h, json={"name": "cardiology opd"}).status_code
        == 409
    )
    assert (
        client.post(f"{API}/clinics/{a2}/departments", headers=h, json={"name": "Cardiology OPD"}).status_code
        == 201
    )
    assert len(client.get(f"{API}/clinics/{a1}/departments", headers=staffed["rec"]).json()) == 1
    assert (
        client.post(
            f"{API}/clinics/{a1}/departments", headers=staffed["rec"], json={"name": "Nope"}
        ).status_code
        == 403
    )
    assert client.get(f"{API}/clinics/{a1}/departments", headers=staffed["b"]["admin"]).status_code == 404
    d, _ = make_doctor(client, h, [a1])
    r = client.put(
        f"{API}/doctors/{d['id']}/clinics/{a1}", headers=h, json={"department_id": dept.json()["id"]}
    )
    assert r.status_code == 200 and r.json()["clinics"][0]["department_id"] == dept.json()["id"]
    other = client.post(f"{API}/clinics/{a2}/departments", headers=h, json={"name": "Skin"}).json()
    bad = client.put(f"{API}/doctors/{d['id']}/clinics/{a1}", headers=h, json={"department_id": other["id"]})
    assert bad.status_code == 404  # department of another clinic


def test_documents_upload_and_authorisation(client, staffed):
    a1 = cid(staffed)
    d, dh = make_doctor(client, admin(staffed), [a1])
    base = f"{API}/doctors/{d['id']}"
    up = client.post(
        f"{base}/documents",
        headers=admin(staffed),
        data={"kind": "registration_certificate"},
        files={"file": ("cert.pdf", PDF, "application/pdf")},
    )
    assert up.status_code == 201
    doc = up.json()
    assert doc["content_type"] == "application/pdf" and "storage_key" not in doc
    dl = client.get(f"{base}/documents/{doc['id']}", headers=admin(staffed))
    assert dl.status_code == 200 and dl.content == PDF
    assert (
        dl.headers["x-content-type-options"] == "nosniff"
        and "attachment" in dl.headers["content-disposition"]
    )
    assert client.get(f"{base}/documents/{doc['id']}", headers=dh).status_code == 200  # the doctor themself
    assert client.get(f"{base}/documents/{doc['id']}", headers=staffed["rec"]).status_code == 403
    assert client.get(f"{base}/documents/{doc['id']}", headers=staffed["b"]["admin"]).status_code == 404
    assert client.get(f"{base}/documents/{doc['id']}").status_code == 401
    listed = client.get(base, headers=admin(staffed)).json()["documents"]
    assert [x["id"] for x in listed] == [doc["id"]]
    assert client.get(base, headers=staffed["rec"]).json().get("documents") is None
    # colleague cannot upload to or read another doctor's documents
    _, other = make_doctor(
        client,
        admin(staffed),
        [a1],
        email="dr.two@alpha.test",
        registration={"council": "MMC", "number": "MMC-9"},
    )
    assert client.get(f"{base}/documents/{doc['id']}", headers=other).status_code == 403
    r = client.post(
        f"{base}/documents",
        headers=other,
        data={"kind": "degree"},
        files={"file": ("d.pdf", PDF, "application/pdf")},
    )
    assert r.status_code == 403
    # the doctor may upload their own, and an admin or the doctor can delete
    mine = client.post(
        f"{base}/documents",
        headers=dh,
        data={"kind": "degree"},
        files={"file": ("../../etc/passwd.pdf", PDF, "application/pdf")},
    )
    assert (
        mine.status_code == 201 and "/" not in mine.json()["filename"] and ".." not in mine.json()["filename"]
    )
    assert client.delete(f"{base}/documents/{doc['id']}", headers=dh).status_code == 204
    assert client.get(f"{base}/documents/{doc['id']}", headers=admin(staffed)).status_code == 404


def test_upload_validation(client, staffed):
    d, _ = make_doctor(client, admin(staffed), [cid(staffed)])
    base, h = f"{API}/doctors/{d['id']}", admin(staffed)

    def up(content, name="x.pdf", ctype="application/pdf", kind="other"):
        return client.post(
            f"{base}/documents", headers=h, data={"kind": kind}, files={"file": (name, content, ctype)}
        )

    assert up(b"MZ\x90\x00 not a pdf").status_code == 415  # content decides, not the declared type
    assert up(b"<script>alert(1)</script>", "x.pdf", "application/pdf").status_code == 415
    assert up(b"").status_code == 422
    assert up(PDF + b"0" * (5 * 1024 * 1024)).status_code == 413
    assert up(PDF, kind="passport").status_code == 422
    assert up(PNG, "scan.png", "image/png").status_code == 201


def test_photo_upload_replace_and_access(client, staffed):
    a1 = cid(staffed)
    d, dh = make_doctor(client, admin(staffed), [a1])
    base = f"{API}/doctors/{d['id']}"
    assert client.get(f"{base}/photo", headers=staffed["rec"]).status_code == 404  # none yet
    assert (
        client.put(
            f"{base}/photo", headers=admin(staffed), files={"file": ("p.pdf", PDF, "application/pdf")}
        ).status_code
        == 415
    )
    assert (
        client.put(f"{base}/photo", headers=dh, files={"file": ("me.png", PNG, "image/png")}).status_code
        == 204
    )
    assert (
        client.put(
            f"{base}/photo", headers=admin(staffed), files={"file": ("me2.png", PNG + b"1", "image/png")}
        ).status_code
        == 204
    )
    got = client.get(f"{base}/photo", headers=staffed["rec"])
    assert got.status_code == 200 and got.content == PNG + b"1" and got.headers["content-type"] == "image/png"
    assert client.get(base, headers=staffed["rec"]).json()["has_photo"] is True
    assert client.get(f"{base}/photo", headers=staffed["b"]["admin"]).status_code == 404
    assert client.get(f"{base}/photo").status_code == 401
    # the photo is not listed as a credential document
    assert client.get(base, headers=admin(staffed)).json()["documents"] == []


def test_doctor_created_via_user_api_gets_profile_and_cannot_be_role_edited(client, staffed):
    a1 = cid(staffed)
    u, _ = make_user(client, admin(staffed), "legacy.doc@alpha.test", "doctor", [a1])
    docs = client.get(f"{API}/doctors", headers=admin(staffed)).json()
    assert any(x["user_id"] == u["id"] for x in docs)
    r = client.put(
        f"{API}/users/{u['id']}/roles",
        headers=admin(staffed),
        json=[{"role": "receptionist", "clinic_ids": [a1]}],
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "doctor_managed_elsewhere"
    r = client.put(
        f"{API}/users/{staffed['a']['admin'] and u['id']}/roles",
        headers=admin(staffed),
        json=[{"role": "doctor", "clinic_ids": [a1]}],
    )
    assert r.status_code == 409


def test_staff_management(client, staffed):
    a1, a2 = cid(staffed), staffed["a2"]["id"]
    h = admin(staffed)
    rec2, _ = make_user(client, h, "rec2@alpha.test", "receptionist", [a2])
    make_doctor(client, h, [a1])
    staff = client.get(f"{API}/staff", headers=h).json()
    roles = {m["role"] for u in staff for m in u["memberships"]}
    assert roles == {"clinic_admin", "receptionist"}  # doctors are not in the staff list
    by_clinic = client.get(f"{API}/staff", headers=h, params={"clinic_id": a2, "role": "receptionist"}).json()
    assert [u["email"] for u in by_clinic] == ["rec2@alpha.test"]
    assert client.get(f"{API}/staff", headers=h, params={"status": "pending"}).json() == []
    upd = client.patch(
        f"{API}/users/{rec2['id']}", headers=h, json={"phone": "9811100000", "designation": "Front desk lead"}
    )
    assert upd.json()["phone"] == "9811100000" and upd.json()["designation"] == "Front desk lead"
    client.patch(f"{API}/users/{rec2['id']}/status", headers=h, json={"status": "inactive"})
    assert [
        u["email"] for u in client.get(f"{API}/staff", headers=h, params={"status": "inactive"}).json()
    ] == ["rec2@alpha.test"]
    hist = client.get(f"{API}/users/{rec2['id']}/history", headers=h).json()
    assert {"user.create", "user.update", "user.status_change"} <= {e["action"] for e in hist}
    assert client.get(f"{API}/staff", headers=staffed["rec"]).status_code == 403
    assert client.get(f"{API}/users/{rec2['id']}/history", headers=staffed["b"]["admin"]).status_code == 404


def test_doctor_changes_are_audited(client, staffed):
    a1 = cid(staffed)
    d, _ = make_doctor(client, admin(staffed), [a1])
    client.put(
        f"{API}/doctors/{d['id']}/clinics/{a1}", headers=admin(staffed), json={"consultation_fee": "700"}
    )
    client.post(f"{API}/doctors/{d['id']}/verification", headers=admin(staffed), json={"status": "verified"})
    events = client.get(f"{API}/audit-events", headers=admin(staffed), params={"limit": 200}).json()
    actions = {e["action"] for e in events}
    assert {"doctor.create", "doctor.clinic_change", "doctor.verification"} <= actions
    assert activate and login and make_clinic  # imported helpers used elsewhere
