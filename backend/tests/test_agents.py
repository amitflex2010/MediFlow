"""Agent keys, tool boundaries, confirmed actions, and the MCP program in front of them."""

import json
from datetime import date, timedelta

import anyio
import mcp_types as types
import pytest
from mcp import Client
from sqlalchemy import text

from app.modules.agents import service
from mcp_server.server import build_server
from tests.conftest import register_patient
from tests.test_appointments import API
from tests.test_consultations import in_room, start


def call(client, method, path, headers, expect, **kw):
    r = client.request(method, f"{API}{path}", headers=headers, **kw)
    assert r.status_code == expect, r.text
    return r.json() if r.content else None


def key(client, headers, can_act=False, **over):
    body = {"name": "test agent", "can_act": can_act, "days": 30, **over}
    made = call(client, "post", "/agent-keys", headers, 201, json=body)
    return {"Authorization": f"Bearer {made['key']}"}, made


def use(client, agent, tool, expect=200, **args):
    return call(client, "post", f"/agent/tools/{tool}", agent, expect, json=args)


def agents(client, w, on=True):
    body = {"clinic_id": w["c1"], "agents_enabled": on}
    return call(client, "put", "/ai/clinic-setting", w["admin"], 200, json=body)


def agree(client, w, yes=True):
    path = f"/me/patients/{w['profile']['id']}/ai-consents/{w['c1']}"
    return call(client, "put", path, w["pat"], 200, json={"agents": yes})


def code(body):
    return body["error"]["code"]


def names(client, agent):
    return {t["name"] for t in call(client, "get", "/agent/tools", agent, 200)}


def today():
    return date.today().isoformat()


@pytest.fixture
def world(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    return w, a


def test_a_key_works_only_on_agent_endpoints_and_stops_when_it_should(client, world, db):
    w, _ = world
    agent, made = key(client, w["pat"])
    assert made["key"].startswith("mfa_")
    assert (
        db.execute(text("select count(*) from agent_keys where key_hash = :k"), {"k": made["key"]}).scalar()
        == 0
    )
    use(client, agent, "list_clinics")
    call(client, "get", "/me/patients", agent, 401)  # not a sign-in token
    call(client, "post", "/agent/tools/list_clinics", w["pat"], 401, json={})  # and the reverse
    listed = call(client, "get", "/agent-keys", w["pat"], 200)
    assert listed[0]["active"] is True and "key" not in listed[0]

    mine = "where id in (select user_id from agent_keys)"
    for broken, mended in (
        ("update agent_keys set expires_at = now() - interval '1 minute'",
         "update agent_keys set expires_at = now() + interval '1 day'"),
        (f"update users set token_version = token_version + 1 {mine}",  # "revoke sessions"
         f"update users set token_version = token_version - 1 {mine}"),
        (f"update users set status = 'suspended' {mine}", f"update users set status = 'active' {mine}"),
    ):  # fmt: skip
        db.execute(text(broken))
        db.commit()
        use(client, agent, "list_clinics", 401)
        db.execute(text(mended))
        db.commit()
        use(client, agent, "list_clinics")

    other, _ = register_patient(client, email="thief@example.test", phone="9000000055")
    call(client, "delete", f"/agent-keys/{made['id']}", other, 404)
    call(client, "delete", f"/agent-keys/{made['id']}", w["pat"], 204)
    use(client, agent, "list_clinics", 401)


def test_read_only_keys_and_roles_see_only_their_tools(client, world):
    w, _ = world
    reading, _ = key(client, w["pat"])
    assert "propose_booking" not in names(client, reading) and "find_patients" not in names(client, reading)
    assert code(use(client, reading, "confirm_action", 403, proposal_id=w["c1"])) == "forbidden"
    acting, _ = key(client, w["pat"], can_act=True)
    assert "propose_booking" in names(client, acting) and "propose_reminder" not in names(client, acting)
    staff, _ = key(client, w["dhead"])
    assert "find_patients" in names(client, staff) and "my_overview" not in names(client, staff)


def test_staff_need_the_clinic_switch_and_stay_inside_their_clinics(client, world, two_tenants):
    w, a = world
    staff, _ = key(client, w["dhead"])
    q = {"clinic_id": w["c1"], "day": today()}
    assert code(use(client, staff, "clinic_summary", 409, **q)) == "agents_disabled"
    hidden = use(client, staff, "find_appointments", from_date=today(), to_date=today())
    assert hidden["appointments"] == [] and hidden["hidden_clinics_without_agents"] >= 1
    agents(client, w)
    summary = use(client, staff, "clinic_summary", **q)
    assert summary["appointments_by_status"] and "patient" not in json.dumps(summary)
    seen = use(client, staff, "find_appointments", from_date=today(), to_date=today())["appointments"]
    assert seen[0]["patient"].endswith(".")  # first name and initial only
    outsider = two_tenants["b"]["clinic"]["id"]
    use(client, staff, "clinic_summary", 404, clinic_id=outsider, day=today())
    use(client, staff, "find_patients", 404, clinic_id=outsider, query="abc")


def test_history_needs_the_treating_doctor_and_its_own_consent(client, world, db):
    w, a = world
    staff, _ = key(client, w["dhead"])
    body = {"kind": "allergy", "name": "Penicillin"}
    call(client, "post", f"/appointments/{a['id']}/clinical-items", w["dhead"], 201, json=body)
    agents(client, w)
    ask = {"appointment_id": a["id"]}
    assert code(use(client, staff, "patient_history", 409, **ask)) == "agent_consent_missing"
    # agreeing to the built-in AI is not agreeing to outside agents
    call(client, "put", "/ai/clinic-setting", w["admin"], 200, json={"clinic_id": w["c1"], "enabled": True})
    path = f"/me/patients/{w['profile']['id']}/ai-consents/{w['c1']}"
    call(client, "put", path, w["pat"], 200, json={"granted": True})
    use(client, staff, "patient_history", 409, **ask)
    agree(client, w)
    out = use(client, staff, "patient_history", **ask)
    assert any("Penicillin" in line for line in out["records"])
    assert w["profile"]["first_name"] not in json.dumps(out)
    history = call(client, "get", f"/me/patients/{w['profile']['id']}/access-history", w["pat"], 200)
    assert "Read records through an AI agent" in {h["action"] for h in history}
    rec, _ = key(client, w["rec"])
    use(client, rec, "patient_history", 403, **ask)  # not the treating doctor
    db.execute(
        text("update patients set relationship = 'child', date_of_birth = '2000-01-01' where id = :id"),
        {"id": w["profile"]["id"]},
    )
    db.commit()
    assert code(use(client, staff, "patient_history", 409, **ask)) == "agent_consent_missing"


def free_slot(client, agent, w):
    doctors = use(client, agent, "list_doctors", clinic_id=w["c1"])["doctors"]
    for ahead in range(1, 8):
        day = (date.today() + timedelta(days=ahead)).isoformat()
        found = use(
            client,
            agent,
            "doctor_availability",
            doctor_id=doctors[0]["doctor_id"],
            clinic_id=w["c1"],
            day=day,
        )
        if found["free_slots"]:
            return doctors[0]["doctor_id"], found["free_slots"][0]
    raise AssertionError("no free slot in the next week")


def booking(client, agent, w):
    doctor, slot = free_slot(client, agent, w)
    return {"patient_id": w["profile"]["id"], "doctor_id": doctor, "clinic_id": w["c1"], "start_at": slot}


def count(db, sql):
    db.commit()
    return db.execute(text(sql)).scalar()


def test_an_action_runs_only_after_confirmation_and_only_once(client, world, db):
    w, _ = world
    agent, _ = key(client, w["pat"], can_act=True)
    before = count(db, "select count(*) from appointments")
    proposal = use(client, agent, "propose_booking", **booking(client, agent, w))
    assert proposal["summary"].startswith("Book in person appointment for")
    assert count(db, "select count(*) from appointments") == before
    other, _ = key(client, w["pat"], can_act=True)
    use(client, other, "confirm_action", 404, proposal_id=proposal["proposal_id"])  # bound to its key
    done = use(client, agent, "confirm_action", proposal_id=proposal["proposal_id"])
    again = use(client, agent, "confirm_action", proposal_id=proposal["proposal_id"])
    assert again["already_done"] and again["reference"] == done["reference"]
    assert count(db, "select count(*) from appointments") == before + 1

    stale = use(client, agent, "propose_booking", **booking(client, agent, w))
    db.execute(text("update agent_proposals set expires_at = now() where status = 'pending'"))
    db.commit()
    assert code(use(client, agent, "confirm_action", 409, proposal_id=stale["proposal_id"])) == "not_pending"
    dropped = use(client, agent, "propose_booking", **booking(client, agent, w))
    use(client, agent, "cancel_action", proposal_id=dropped["proposal_id"])
    use(client, agent, "confirm_action", 409, proposal_id=dropped["proposal_id"])
    assert count(db, "select count(*) from appointments") == before + 1


def test_task_and_reminder_need_permission_and_are_not_duplicated(client, world, db):
    w, a = world
    agents(client, w)
    staff, _ = key(client, w["rec"], can_act=True)
    task = use(
        client, staff, "propose_follow_up_task", clinic_id=w["c1"], patient_id=w["profile"]["id"],
        due_date=today(), note="Call about the blood test",
    )  # fmt: skip
    use(client, staff, "confirm_action", proposal_id=task["proposal_id"])
    rows = call(client, "get", f"/clinics/{w['c1']}/follow-up-tasks", w["rec"], 200)
    assert [r["status"] for r in rows] == ["open"]
    call(client, "post", f"/clinics/{w['c1']}/follow-up-tasks/{rows[0]['id']}/done", w["rec"], 204)
    call(client, "get", f"/clinics/{w['c1']}/follow-up-tasks", w["pat"], 404)

    db.execute(
        text(
            "update appointments set status = 'confirmed', start_at = now() + interval '3 days', "
            "end_at = now() + interval '3 days 15 minutes' where id = :id"
        ),
        {"id": a["id"]},
    )
    db.commit()
    reminders = "select count(*) from notifications where event = 'reminder'"
    before = count(db, reminders)
    first = use(client, staff, "propose_reminder", appointment_id=a["id"])
    use(client, staff, "confirm_action", proposal_id=first["proposal_id"])
    sent = count(db, reminders)
    assert sent > before
    second = use(client, staff, "propose_reminder", appointment_id=a["id"])
    use(client, staff, "confirm_action", proposal_id=second["proposal_id"])
    assert count(db, reminders) == sent


def test_every_call_is_audited_without_its_arguments_and_limited(client, world, db, monkeypatch):
    w, _ = world
    staff, _ = key(client, w["dhead"])
    use(client, staff, "find_patients", 409, clinic_id=w["c1"], query="Zebediah")
    use(client, staff, "no_such_tool", 403)
    use(client, staff, "find_patients", 422, clinic_id="nonsense")
    logged = count(db, "select string_agg(details::text, ' ') from audit_events where action like 'agent.%'")
    assert "Zebediah" not in logged and "agents_disabled" in logged
    assert count(db, "select count(*) from audit_events where action = 'agent.tool'") == 3
    monkeypatch.setattr(service, "CALLS_PER_10_MIN", 3)
    assert code(use(client, staff, "list_clinics", 429)) == "too_many_calls"


# ---------------- the MCP program ----------------


class Http:
    """The test client with the agent key added, as the real program's HTTP client would have it."""

    def __init__(self, client, agent):
        self.client, self.agent = client, agent

    def request(self, method, url, **kw):
        return self.client.request(method, url, headers=self.agent, **kw)


def through_mcp(client, agent, args, answer=None, mode="auto"):
    """Proposes a booking through MCP. `answer` is what the person clicks; None: the app cannot ask."""
    seen: dict = {}

    async def person(context, params):
        seen["question"] = params.message
        return types.ElicitResult(action=answer, content={})

    async def go():
        server = build_server(Http(client, agent))
        kw = {"elicitation_callback": person} if answer else {}
        async with Client(server, mode=mode, **kw) as mcp:
            seen["protocol"] = mcp.protocol_version
            seen["tools"] = {t.name for t in (await mcp.list_tools()).tools}
            seen["prompts"] = len((await mcp.list_prompts()).prompts)
            result = await mcp.call_tool("propose_booking", args)
            seen["text"] = result.content[0].text
            if answer:  # the model may not decide for the person
                forged = await mcp.call_tool("confirm_action", {"proposal_id": args["patient_id"]})
                seen["forged_refused"] = forged.is_error
            else:
                pid = {"proposal_id": json.loads(seen["text"])["proposal_id"]}
                seen["confirmed"] = (await mcp.call_tool("confirm_action", pid)).content[0].text

    anyio.run(go)
    return seen


@pytest.mark.parametrize("mode", ["auto", "legacy"])  # new and old protocol ask differently
def test_mcp_asks_the_person_where_the_app_can(client, world, db, mode):
    w, _ = world
    agent, _ = key(client, w["pat"], can_act=True)
    before = count(db, "select count(*) from appointments")
    no = through_mcp(client, agent, booking(client, agent, w), answer="decline", mode=mode)
    print("protocol", no["protocol"])
    assert "confirm_action" not in no["tools"] and no["forged_refused"] and no["prompts"] == 4
    assert "Book in person" in no["question"] and count(db, "select count(*) from appointments") == before
    through_mcp(client, agent, booking(client, agent, w), answer="accept", mode=mode)
    assert count(db, "select count(*) from appointments") == before + 1
    by = "select details->>'confirmed_by' from audit_events where action = 'agent.action' and "
    assert count(db, by + "details->>'outcome' = 'done'") == "prompt"


def test_mcp_falls_back_to_a_yes_in_the_chat(client, world, db):
    w, _ = world
    agent, _ = key(client, w["pat"], can_act=True)
    before = count(db, "select count(*) from appointments")
    out = through_mcp(client, agent, booking(client, agent, w))
    assert "confirm_action" in out["tools"] and "Nothing has happened yet" in out["text"]
    assert "reference" in out["confirmed"]
    assert count(db, "select count(*) from appointments") == before + 1
    assert (
        count(db, "select details->>'confirmed_by' from audit_events where action = 'agent.action'") == "chat"
    )
