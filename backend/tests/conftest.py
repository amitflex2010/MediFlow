import os
import uuid

import pytest

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://mediflow:mediflow@localhost:5432/mediflow_test",
)
# Must be set before the app (and its engine) is imported.
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["ENVIRONMENT"] = "development"
os.environ["OPENAI_API_KEY"] = ""  # tests never call a model, whatever .env says
os.environ["RATE_LIMIT_FACTOR"] = "1000"  # every test request comes from one address
os.environ.setdefault("STORAGE_DIR", __import__("tempfile").mkdtemp(prefix="mediflow-test-"))

from tests import clock  # noqa: E402

os.environ["PGOPTIONS"] = clock.database_options()  # before the first connection

import email_validator  # noqa: E402

email_validator.TEST_ENVIRONMENT = True  # allow .test domains in fixtures

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from alembic import command  # noqa: E402
from app.core.permissions import Role  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.identity.models import Membership, User  # noqa: E402

PASSWORD = "Str0ng-passw0rd"


@pytest.fixture(scope="session", autouse=True)
def _database():
    url = make_url(TEST_DB_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if not c.scalar(text("select 1 from pg_database where datname=:n"), {"n": url.database}):
            c.execute(text(f'create database "{url.database}"'))
    admin.dispose()
    with engine.begin() as c:
        c.exec_driver_sql(clock.DATABASE_SQL)
    cfg = Config("alembic.ini")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")  # tests run on the migrated schema
    yield


@pytest.fixture(scope="session", autouse=True)
def _clock():
    """Keeps day-of rules independent of the time the suite runs at; see tests/clock.py."""
    clock.install()


@pytest.fixture(autouse=True)
def _clean():
    yield
    with engine.begin() as c:
        tables = c.scalars(
            text(
                "select tablename from pg_tables where schemaname='public' "
                "and tablename not in ('alembic_version', 'diagnoses')"  # diagnoses: reference data seeded by migration
            )
        ).all()
        c.execute(text("truncate " + ",".join(tables) + " restart identity cascade"))
        # truncation also wipes the platform specialisation catalogue seeded by migration
        for name in ("General Medicine", "Cardiology", "Paediatrics"):
            c.execute(text("insert into specializations (name) values (:n)"), {"n": name})
        # ...and the platform medicine list (truncating tenants cascades to the medicines table)
        for generic, strength, form in (
            ("Paracetamol", "500 mg", "Tablet"),
            ("Paracetamol", "650 mg", "Tablet"),
            ("Amoxicillin", "500 mg", "Capsule"),
        ):
            c.execute(
                text(
                    "insert into medicines (generic_name, strength, dosage_form, route) values (:g, :s, :f, 'Oral')"
                ),
                {"g": generic, "s": strength, "f": form},
            )
        cbc = c.execute(
            text(
                "insert into lab_tests (name, category, kind, sample_type) "
                "values ('Complete blood count', 'Haematology', 'lab', 'Blood') returning id"
            )
        ).scalar()
        c.execute(
            text(
                "insert into lab_test_parameters (test_id, position, name, unit) "
                "values (:t, 1, 'Haemoglobin', 'g/dL')"
            ),
            {"t": cbc},
        )
        c.execute(
            text(
                "insert into specializations (name, parent_id) select 'Interventional Cardiology', id "
                "from specializations where name = 'Cardiology'"
            )
        )


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


@pytest.fixture
def super_admin(db):
    u = User(
        email="root@platform.test", full_name="Root", status="active", password_hash=hash_password(PASSWORD)
    )
    db.add(u)
    db.flush()
    db.add(Membership(user_id=u.id, clinic_id=None, role=Role.SUPER_ADMIN))
    db.commit()
    return u


def login(client, email, password=PASSWORD):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def platform(client, super_admin):
    return login(client, super_admin.email)


def activate(client, token, password=PASSWORD):
    r = client.post("/api/v1/auth/activate", json={"token": token, "password": password})
    assert r.status_code == 204, r.text


def make_tenant(client, platform, slug, owner_email=None):
    owner_email = owner_email or f"owner@{slug}.test"
    r = client.post(
        "/api/v1/platform/tenants",
        headers=platform,
        json={
            "name": slug.title() + " Health",
            "slug": slug,
            "owner_email": owner_email,
            "owner_name": "Owner",
        },
    )
    assert r.status_code == 201, r.text
    t = r.json()
    activate(client, t["activation_token"])
    return t, login(client, owner_email)


def make_clinic(client, headers, code="MAIN", name="Main Clinic"):
    r = client.post("/api/v1/clinics", headers=headers, json={"name": name, "code": code})
    assert r.status_code == 201, r.text
    return r.json()


def make_user(client, headers, email, role, clinic_ids=()):
    r = client.post(
        "/api/v1/users",
        headers=headers,
        json={"email": email, "full_name": "Some Person", "role": role, "clinic_ids": list(clinic_ids)},
    )
    assert r.status_code == 201, r.text
    u = r.json()
    activate(client, u["activation_token"])
    return u, login(client, email)


@pytest.fixture
def two_tenants(client, platform):
    ta, admin_a = make_tenant(client, platform, "alpha")
    tb, admin_b = make_tenant(client, platform, "bravo")
    return {
        "a": {"tenant": ta, "admin": admin_a, "clinic": make_clinic(client, admin_a, "A1")},
        "b": {"tenant": tb, "admin": admin_b, "clinic": make_clinic(client, admin_b, "B1")},
    }


__all__ = ["uuid"]


def patient_payload(**over):
    base = {
        "first_name": "Asha",
        "last_name": "Verma",
        "date_of_birth": "1990-05-14",
        "gender": "female",
        "mobile": "9876543210",
        "email": "asha@pat.test",
        "password": PASSWORD,
    }
    base.update(over)
    return base


def register_patient(client, **over):
    """Returns (auth headers, own profile)."""
    r = client.post("/api/v1/auth/register-patient", json=patient_payload(**over))
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    profiles = client.get("/api/v1/me/patients", headers=headers).json()
    return headers, profiles[0]


@pytest.fixture
def staffed(client, two_tenants):
    """Tenant A: clinics A1 and A2, receptionist+doctor on A1. Tenant B: clinic B1."""
    a, b = two_tenants["a"], two_tenants["b"]
    a2 = make_clinic(client, a["admin"], "A2", "Second Clinic")
    _, rec = make_user(client, a["admin"], "rec@alpha.test", "receptionist", [a["clinic"]["id"]])
    _, doc = make_user(client, a["admin"], "doc@alpha.test", "doctor", [a["clinic"]["id"]])
    return {"a": a, "b": b, "a2": a2, "rec": rec, "doc": doc}


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def spec_id(client, headers, name="Cardiology"):
    items = client.get("/api/v1/specializations", headers=headers).json()
    return next(s["id"] for s in items if s["name"] == name)


def doctor_payload(clinic_ids, specs=(), **over):
    body = {
        "email": "dr.rao@alpha.test",
        "full_name": "Dr Anil Rao",
        "phone": "9800000001",
        "qualifications": [{"degree": "MBBS", "institution": "AIIMS", "year": 2005}],
        "experience_years": 15,
        "bio": "General physician",
        "registration": {"council": "Maharashtra Medical Council", "number": "MMC-12345", "year": 2006},
        "specializations": [{"specialization_id": s, "is_primary": i == 0} for i, s in enumerate(specs)],
        "clinics": [
            {
                "clinic_id": c,
                "consultation_fee": "500.00",
                "follow_up_fee": "250",
                "consultation_types": ["in_person"],
            }
            for c in clinic_ids
        ],
    }
    body.update(over)
    return body


def make_doctor(client, admin, clinic_ids, specs=(), **over):
    r = client.post("/api/v1/doctors", headers=admin, json=doctor_payload(clinic_ids, specs, **over))
    assert r.status_code == 201, r.text
    d = r.json()
    activate(client, d["activation_token"])
    return d, login(client, d["email"])
