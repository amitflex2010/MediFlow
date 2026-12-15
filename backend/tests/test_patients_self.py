import threading

from sqlalchemy import select

from app.db.session import SessionLocal
from app.modules.patients import service as patient_service
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.tenants.models import Clinic
from tests.conftest import patient_payload, register_patient

API = "/api/v1"


def test_self_registration_creates_account_and_profile(client):
    h, prof = register_patient(client)
    assert prof["relationship"] == "self" and prof["patient_number"].startswith("MFP-")
    assert prof["mobile"] == "+919876543210"  # normalised
    assert prof["mobile_verified"] is False and prof["profile_complete"] is False
    me = client.get(f"{API}/auth/me", headers=h).json()
    assert [r["role"] for r in me["roles"]] == ["patient"] and me["tenant_id"] is None


def test_registration_validation(client):
    register_patient(client)
    dup = client.post(f"{API}/auth/register-patient", json=patient_payload())
    assert dup.status_code == 409
    for bad in (
        {"email": "n@pat.test", "password": "short1"},
        {"email": "n@pat.test", "mobile": "12345"},
        {"email": "n@pat.test", "date_of_birth": "2999-01-01"},
        {"email": "n@pat.test", "gender": "robot"},
        {"email": "n@pat.test", "mobile": None},
    ):
        assert client.post(f"{API}/auth/register-patient", json=patient_payload(**bad)).status_code == 422


def test_patient_cannot_use_staff_or_admin_apis(client, staffed):
    h, prof = register_patient(client)
    a = staffed["a"]
    assert client.get(f"{API}/users", headers=h).status_code == 403
    assert client.get(f"{API}/clinics", headers=h).status_code == 403
    assert client.get(f"{API}/platform/tenants", headers=h).status_code == 403
    assert client.get(f"{API}/clinics/{a['clinic']['id']}/patients?q=asha", headers=h).status_code == 403
    assert client.get(f"{API}/audit-events", headers=h).status_code == 403


def test_update_and_profile_completion(client):
    h, prof = register_patient(client)
    r = client.patch(
        f"{API}/me/patients/{prof['id']}",
        headers=h,
        json={
            "address": {"line1": "12 MG Road", "city": "Pune"},
            "emergency_contact": {"name": "Ravi", "relationship": "spouse", "mobile": "9123456780"},
            "blood_group": "O+",
            "health_profile": {"height_cm": 160, "weight_kg": 55},
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["profile_complete"] is True and body["blood_group"] == "O+"
    assert body["emergency_contact"]["mobile"] == "+919123456780"
    assert (
        client.patch(f"{API}/me/patients/{prof['id']}", headers=h, json={"blood_group": "Z+"}).status_code
        == 422
    )
    assert (
        client.patch(
            f"{API}/me/patients/{prof['id']}", headers=h, json={"health_profile": {"height_cm": 5}}
        ).status_code
        == 422
    )


def test_family_members_are_independent_profiles(client):
    h, me = register_patient(client)
    r = client.post(
        f"{API}/me/patients",
        headers=h,
        json={
            "first_name": "Ria",
            "last_name": "Verma",
            "date_of_birth": "2018-03-02",
            "gender": "female",
            "relationship": "child",
        },
    )
    assert r.status_code == 201
    kid = r.json()
    assert kid["is_minor"] is True and kid["id"] != me["id"] and kid["patient_number"] != me["patient_number"]
    listed = client.get(f"{API}/me/patients", headers=h).json()
    assert [p["relationship"] for p in listed] == ["self", "child"]  # self first
    assert (
        client.post(
            f"{API}/me/patients",
            headers=h,
            json={"first_name": "X", "date_of_birth": "2000-01-01", "gender": "male", "relationship": "self"},
        ).status_code
        == 422
    )  # only one 'self'


def test_duplicate_handling_for_patients(client):
    h1, me1 = register_patient(client)
    kid = {
        "first_name": "Ria",
        "last_name": "Verma",
        "date_of_birth": "2018-03-02",
        "gender": "female",
        "relationship": "child",
        "mobile": "9876543210",
    }
    assert client.post(f"{API}/me/patients", headers=h1, json=kid).status_code == 201
    # same account adds the same child again: told about its own profile
    again = client.post(f"{API}/me/patients", headers=h1, json=kid)
    assert again.status_code == 409 and again.json()["error"]["details"]["existing_patient_id"]
    # another account adding the same child: blocked WITHOUT leaking anything about the profile
    h2, _ = register_patient(client, email="dad@pat.test", first_name="Dev", mobile="9000000001")
    cross = client.post(f"{API}/me/patients", headers=h2, json=kid)
    assert cross.status_code == 409 and cross.json()["error"]["code"] == "duplicate_patient"
    assert "details" not in cross.text or cross.json()["error"]["details"] is None
    # ambiguous (same name + dob, different phone): needs explicit confirmation
    twin = {**kid, "mobile": "9000000002"}
    amb = client.post(f"{API}/me/patients", headers=h2, json=twin)
    assert amb.status_code == 409 and amb.json()["error"]["code"] == "possible_duplicate"
    assert (
        client.post(f"{API}/me/patients", headers=h2, json={**twin, "confirm_distinct": True}).status_code
        == 201
    )


def test_cannot_touch_someone_elses_profile(client):
    h1, me1 = register_patient(client)
    h2, _ = register_patient(client, email="other@pat.test", mobile="9000000003", first_name="Other")
    assert client.get(f"{API}/me/patients/{me1['id']}", headers=h2).status_code == 404
    assert (
        client.patch(f"{API}/me/patients/{me1['id']}", headers=h2, json={"blood_group": "A+"}).status_code
        == 404
    )
    assert (
        client.post(
            f"{API}/me/patients/{me1['id']}/verify/request", headers=h2, json={"channel": "mobile"}
        ).status_code
        == 404
    )


def test_otp_verification_flow(client):
    h, me = register_patient(client)
    url = f"{API}/me/patients/{me['id']}/verify"
    r = client.post(f"{url}/request", headers=h, json={"channel": "mobile"})
    code = r.json()["dev_code"]
    assert len(code) == 6
    assert client.post(f"{url}/request", headers=h, json={"channel": "mobile"}).status_code == 429
    wrong = "000000" if code != "000000" else "111111"
    assert (
        client.post(f"{url}/confirm", headers=h, json={"channel": "mobile", "code": wrong}).status_code == 400
    )
    ok = client.post(f"{url}/confirm", headers=h, json={"channel": "mobile", "code": code})
    assert ok.status_code == 200 and ok.json()["mobile_verified"] is True
    assert (
        client.post(f"{url}/confirm", headers=h, json={"channel": "mobile", "code": code}).status_code == 400
    )  # single use
    # changing the number clears verification
    new = client.patch(f"{API}/me/patients/{me['id']}", headers=h, json={"mobile": "9811111111"}).json()
    assert new["mobile_verified"] is False


def test_otp_locks_after_too_many_attempts(client):
    h, me = register_patient(client)
    url = f"{API}/me/patients/{me['id']}/verify"
    code = client.post(f"{url}/request", headers=h, json={"channel": "email"}).json()["dev_code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        client.post(f"{url}/confirm", headers=h, json={"channel": "email", "code": wrong})
    assert (
        client.post(f"{url}/confirm", headers=h, json={"channel": "email", "code": code}).status_code == 400
    )


def test_otp_invalid_after_contact_change(client):
    h, me = register_patient(client)
    url = f"{API}/me/patients/{me['id']}/verify"
    code = client.post(f"{url}/request", headers=h, json={"channel": "mobile"}).json()["dev_code"]
    client.patch(f"{API}/me/patients/{me['id']}", headers=h, json={"mobile": "9822222222"})
    assert (
        client.post(f"{url}/confirm", headers=h, json={"channel": "mobile", "code": code}).status_code == 400
    )


def test_one_patient_registers_at_clinics_of_two_tenants(client, two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    h, me = register_patient(client)
    directory = client.get(f"{API}/clinic-directory", headers=h).json()
    assert {c["id"] for c in directory} == {a["clinic"]["id"], b["clinic"]["id"]}
    assert set(directory[0]) == {"id", "name", "city"}  # minimal exposure
    r1 = client.post(
        f"{API}/me/patients/{me['id']}/clinic-registrations", headers=h, json={"clinic_id": a["clinic"]["id"]}
    )
    r2 = client.post(
        f"{API}/me/patients/{me['id']}/clinic-registrations", headers=h, json={"clinic_id": b["clinic"]["id"]}
    )
    assert r1.status_code == r2.status_code == 201
    assert r1.json()["clinic_patient_number"] == "A1-000001"
    assert r2.json()["clinic_patient_number"] == "B1-000001"
    # idempotent
    again = client.post(
        f"{API}/me/patients/{me['id']}/clinic-registrations", headers=h, json={"clinic_id": a["clinic"]["id"]}
    )
    assert again.status_code == 200 and again.json()["id"] == r1.json()["id"]
    # still exactly one global identity
    with SessionLocal() as db:
        assert len(db.scalars(select(Patient)).all()) == 1


def test_clinic_numbers_are_unique_under_concurrency(client, two_tenants):
    clinic_id = two_tenants["a"]["clinic"]["id"]
    ids = []
    for i in range(8):
        _, prof = register_patient(
            client, email=f"p{i}@pat.test", mobile=f"90000000{i:02d}", first_name=f"P{i}"
        )
        ids.append(prof["id"])
    errors = []

    def work(pid):
        try:
            with SessionLocal() as db:
                clinic = db.get(Clinic, clinic_id)
                patient = db.get(Patient, pid)
                patient_service.register_at_clinic(db, clinic, patient, source="staff", actor_id=None)
                db.commit()
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=work, args=(i,)) for i in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    with SessionLocal() as db:
        nums = [r.clinic_patient_number for r in db.scalars(select(ClinicRegistration))]
    assert len(nums) == len(set(nums)) == 8
