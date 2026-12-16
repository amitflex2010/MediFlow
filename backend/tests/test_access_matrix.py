"""Every API operation, called by no one and by each role, against a recorded table of answers.

After a deliberate permission change: UPDATE_ACCESS_MATRIX=1 pytest tests/test_access_matrix.py, then read
the difference before committing it.
"""

import os
import re
import uuid
from pathlib import Path

from tests.test_appointments import book, free_slots, sched, world
from tests.test_labs import PDF

TABLE = Path(__file__).with_name("access_matrix.txt")
PUBLIC = {  # reachable without signing in
    "GET /api/v1/health",
    "GET /api/v1/ready",
    "POST /api/v1/auth/login",
    "POST /api/v1/auth/logout",
    "POST /api/v1/auth/password-reset/request",
    "POST /api/v1/auth/password-reset/confirm",
    "POST /api/v1/auth/activate",
    "POST /api/v1/auth/register-patient",
}
ROLES = ("anyone", "super_admin", "other_tenant", "clinic_admin", "doctor", "receptionist", "patient")
WORDS = {"event": "reminder", "name": "list_clinics"}
# bodies with rules a schema cannot express
BODIES = {
    "POST /api/v1/appointments/{appointment_id}/vitals": {"pulse": 72},
    "POST /api/v1/appointments/{appointment_id}/lab-orders": {"custom": [{"name": "Matrix test"}]},
    "POST /api/v1/reports/{report_id}/results": {"results": [{"name": "Haemoglobin", "value": "13"}]},
}


def example(schema: dict, root: dict, real: dict, name: str = "") -> object:
    """A value the schema accepts, so that a refusal comes from the permission check, not the input check."""
    if "$ref" in schema:
        return example(root["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]], root, real, name)
    options = [o for o in schema.get("anyOf", []) if o.get("type") != "null"]
    if options:
        return example(options[0], root, real, name)
    if "enum" in schema or "const" in schema:
        return schema.get("const", schema.get("enum", [None])[0])
    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties", {})
        return {k: example(props[k], root, real, k) for k in schema.get("required", [])}
    if kind == "array":
        items = example(schema.get("items", {}), root, real, name.removesuffix("s"))
        return [items] * max(schema.get("minItems", 0), 1)
    if kind in ("integer", "number"):
        return schema.get("minimum", schema.get("exclusiveMinimum", 0) + 1)
    if kind == "boolean":
        return False
    form = schema.get("format")
    fixed = {"uuid": real.get(name, str(uuid.UUID(int=1))), "date": "2030-01-07", "email": "x@matrix.test"}
    fixed |= {"date-time": "2030-01-07T04:30:00Z", "time": "10:00:00"}
    if form in fixed:
        return fixed[form]
    if "email" in name:
        return "x@matrix.test"
    if "password" in name:
        return "Matrix-passw0rd1"
    if "mobile" in name or "phone" in name:
        return "9876501234"
    text_ = "matrix-test-value" * 4
    return text_[: max(schema.get("minLength", 0), min(schema.get("maxLength", 8), 8))]


def test_access_matrix(client, platform, two_tenants):
    w = world(client, two_tenants)
    booked = book(client, w["pat"], w, free_slots(client, w["pat"], w)[0])  # something that could leak
    secrets = (w["c1"], w["doctor"]["id"], w["profile"]["id"], booked["id"], "alpha.test", "Asha")
    who = {
        "anyone": {},
        "super_admin": platform,
        "other_tenant": two_tenants["b"]["admin"],
        "clinic_admin": w["admin"],
        "doctor": w["dhead"],
        "receptionist": w["rec"],
        "patient": w["pat"],
    }
    real = {"clinic_id": w["c1"], "doctor_id": w["doctor"]["id"], "patient_id": w["profile"]["id"]}
    real["appointment_id"] = booked["id"]
    bodies = BODIES | {"POST /api/v1/doctors/{doctor_id}/schedules": sched(w["c1"])}
    lines, broken = [], []
    api = client.app.openapi()
    for path, operations in sorted(api["paths"].items()):
        url = re.sub(
            r"\{(\w+)\}",
            lambda m: real.get(m[1]) or WORDS.get(m[1]) or str(uuid.UUID(int=1)),
            path,
        )
        for method, spec in sorted(operations.items()):
            name = f"{method.upper()} {path}"
            names_a_clinic = "{clinic_id}" in path or any(
                p["name"] == "clinic_id" for p in spec.get("parameters", [])
            )
            content = spec.get("requestBody", {}).get("content", {}).get("application/json")
            body = bodies.get(name) or (example(content["schema"], api, real) if content else None)
            upload = "multipart/form-data" in spec.get("requestBody", {}).get("content", {})
            answers = {}
            for role in ROLES:
                client.cookies.clear()
                extra: dict = {"json": body}
                if upload:
                    form = {
                        "title": "Matrix",
                        "report_date": "2026-01-01",
                        "kind": "registration_certificate",
                    }
                    extra = {"data": form, "files": {"file": ("a.pdf", PDF, "application/pdf")}}
                r = client.request(
                    method,
                    url,
                    headers=who[role],
                    params={"clinic_id": w["c1"], "from_date": "2030-01-07"},
                    **extra,
                )
                answers[role] = r.status_code
                if r.status_code == 500:  # 503: AI is not configured in tests
                    broken.append(f"{role}: {name} {r.status_code}")
                # a clinic filter may answer another organisation, but only with nothing of this one's
                if role == "other_tenant" and names_a_clinic and r.status_code < 300:
                    if any(x in r.text for x in secrets):
                        broken.append(f"another organisation read {name}")
            if name not in PUBLIC and answers["anyone"] != 401:
                broken.append(f"open to anyone: {name} {answers['anyone']}")
            lines.append(f"{name}: " + " ".join(f"{k}={v}" for k, v in answers.items()))
    assert not broken, "\n".join(broken)
    table = "\n".join(lines) + "\n"
    if os.environ.get("UPDATE_ACCESS_MATRIX"):
        TABLE.write_text(table, encoding="utf-8")
    assert table == TABLE.read_text(encoding="utf-8"), "permissions changed; see the module docstring"
