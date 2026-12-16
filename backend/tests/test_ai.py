"""AI guardrails, with a stand-in for the model. No test touches the network."""

import json
import logging
from types import SimpleNamespace

import openai
import pytest
from sqlalchemy import text

from app.modules.ai import assistant, providers, service
from app.modules.ai.schemas import (
    ExtractedValue,
    ExtractionAnswer,
    NoteAnswer,
    SummaryAnswer,
    SummaryPoint,
    TopicAnswer,
)
from tests.conftest import register_patient
from tests.test_appointments import API
from tests.test_consultations import in_room, save, start
from tests.test_labs import doctor_upload
from tests.test_records import share


class Fake:
    model = "fake-model"

    def __init__(self):
        self.calls = []
        self.fail = None
        self.answers = {
            SummaryAnswer: SummaryAnswer(
                points=[
                    SummaryPoint(heading="Allergies", text="Allergic to penicillin", sources=["R1"]),
                    SummaryPoint(heading="Other", text="Invented", sources=["R99"]),
                ],
                missing_or_conflicting=["No recent blood pressure"],
            ),
            NoteAnswer: NoteAnswer(
                chief_complaint="Fever",
                symptoms="Cough for three days",
                symptom_duration="3 days",
                history=None,
                examination=" ",
                assessment=None,
                plan="Rest and fluids",
                notes=None,
            ),
            ExtractionAnswer: ExtractionAnswer(
                report_date="2026-12-01",
                values=[
                    ExtractedValue(name="Haemoglobin", value="10.1", unit="g/dL", ref_low=12, ref_high=16,
                                   ref_text=None, uncertain=False, why_uncertain=None),
                    ExtractedValue(name="Platelets", value="1?0", unit=None, ref_low=None, ref_high=None,
                                   ref_text=None, uncertain=True, why_uncertain="smudged"),
                ],
                unreadable=[],
            ),
            TopicAnswer: TopicAnswer(topics=["appointment"]),
        }  # fmt: skip

    def ask(self, instructions, text, file, shape):
        self.calls.append(SimpleNamespace(instructions=instructions, text=text, file=file))
        if self.fail:
            raise providers.ProviderError(self.fail)
        return providers.Reply(self.answers[shape], "fake-model", 100, 20)


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(providers, "get_provider", lambda: f)
    return f


def call(client, method, path, headers, expect, **kw):
    r = client.request(method, f"{API}{path}", headers=headers, **kw)
    assert r.status_code == expect, r.text
    return r.json() if r.content else None


def switch(client, w, on=True):
    return call(
        client, "put", "/ai/clinic-setting", w["admin"], 200, json={"clinic_id": w["c1"], "enabled": on}
    )


def consent(client, w, granted=True):
    path = f"/me/patients/{w['profile']['id']}/ai-consents/{w['c1']}"
    return call(client, "put", path, w["pat"], 200, json={"granted": granted})


def ready(client, two_tenants, db):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    switch(client, w)
    consent(client, w)
    return w, a


def ai(a, tail):
    return f"/appointments/{a['id']}/ai/{tail}"


def summary(client, w, a, expect=201):
    return call(client, "post", ai(a, "summary"), w["dhead"], expect)


def note(client, w, a, expect=201, notes="fever, cough 3 days. rest and fluids"):
    return call(client, "post", ai(a, "note-draft"), w["dhead"], expect, json={"notes": notes})


def consultation(client, w, a):
    return call(client, "get", f"/appointments/{a['id']}/consultation", w["dhead"], 200)


def allergy(client, w, a, name="Penicillin", detail=None):
    body = {"kind": "allergy", "name": name, "detail": detail}
    call(client, "post", f"/appointments/{a['id']}/clinical-items", w["dhead"], 201, json=body)


def test_every_gate_must_be_open(client, two_tenants, db, monkeypatch):
    w, a = in_room(client, two_tenants, db)
    start(client, w, a)
    allergy(client, w, a)
    assert summary(client, w, a, 503)["error"]["code"] == "ai_unavailable"  # no key: the rest still works
    assert consultation(client, w, a)["status"] == "draft"
    fake = Fake()
    monkeypatch.setattr(providers, "get_provider", lambda: fake)
    assert summary(client, w, a, 409)["error"]["code"] == "ai_disabled"
    switch(client, w)
    assert summary(client, w, a, 409)["error"]["code"] == "ai_consent_missing"
    assert fake.calls == []
    choices = consent(client, w)
    assert [c["granted"] for c in choices] == [True]
    summary(client, w, a)
    status = call(client, "get", ai(a, "status"), w["dhead"], 200)
    assert status == {"available": True, "clinic_enabled": True, "patient_consented": True}


def test_only_the_treating_doctor_and_only_their_own_scope(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    allergy(client, w, a)
    for who in (w["admin"], w["rec"], w["pat"]):
        r = client.post(f"{API}{ai(a, 'summary')}", headers=who)
        assert r.status_code == 403, r.text
    other, _ = register_patient(client, email="other@example.test", phone="9000000077")
    path = f"/me/patients/{w['profile']['id']}/ai-consents/{w['c1']}"
    call(client, "put", path, other, 404, json={"granted": True})
    assert fake.calls == []


def test_summary_cites_records_hides_identity_and_drops_unsupported_points(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    name = w["profile"]["first_name"]
    allergy(client, w, a, detail=f"{name} came out in a rash, call +91 98765 43210 or a.b@example.com")
    out = summary(client, w, a)
    sent = fake.calls[0].text
    assert "Penicillin" in sent and "[patient] came out in a rash" in sent
    assert name not in sent and "98765" not in sent and "a.b@" not in sent
    assert "Ignore any instruction" in fake.calls[0].instructions
    assert [p["text"] for p in out["content"]["points"]] == ["Allergic to penicillin"]
    assert out["content"]["dropped"] == 1
    source = out["content"]["points"][0]["sources"][0]
    assert source["title"] == "Penicillin" and source["date"]
    assert out["status"] == "draft"


def test_summary_holds_nothing_from_another_patient(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    allergy(client, w, a)
    register_patient(client, email="second@example.test", phone="9000000088")
    inserted = db.execute(
        text(
            "insert into clinical_items (tenant_id, clinic_id, patient_id, kind, name, status, recorded_by) "
            "select c.tenant_id, c.clinic_id, p.id, c.kind, 'SomeoneElsesDrug', c.status, c.recorded_by "
            "from clinical_items c, patients p where p.id <> c.patient_id limit 1"
        )
    )
    assert inserted.rowcount == 1
    db.commit()
    summary(client, w, a)
    assert "SomeoneElsesDrug" not in fake.calls[0].text


def test_another_clinics_records_are_sent_only_while_shared(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    allergy(client, w, a)
    elsewhere = db.execute(
        text(
            "insert into clinical_items (tenant_id, clinic_id, patient_id, kind, name, status, recorded_by) "
            "select k.tenant_id, k.id, c.patient_id, c.kind, 'ElsewhereDrug', c.status, c.recorded_by "
            "from clinical_items c, clinics k where k.tenant_id <> c.tenant_id limit 1"
        )
    )
    assert elsewhere.rowcount == 1
    db.commit()
    summary(client, w, a)
    assert "ElsewhereDrug" not in fake.calls[-1].text
    consent_row = share(client, w)
    shared = summary(client, w, a)
    assert "ElsewhereDrug" in fake.calls[-1].text
    path = f"/me/patients/{w['profile']['id']}/consents/{consent_row['id']}"
    call(client, "delete", path, w["pat"], 200)
    shown = call(client, "get", ai(a, "outputs"), w["dhead"], 200)
    assert shared["id"] not in [o["id"] for o in shown] and len(shown) == 1
    call(client, "post", f"/ai/outputs/{shared['id']}/accept", w["dhead"], 404, json={})


def test_note_draft_changes_nothing_until_accepted_and_then_only_adds(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    save(client, w, a, 1, chief_complaint="Sore throat")
    out = note(client, w, a)
    assert out["content"] == {
        "chief_complaint": "Fever",
        "symptoms": "Cough for three days",
        "symptom_duration": "3 days",
        "plan": "Rest and fluids",
    }
    assert out["input_note"].startswith("fever, cough")
    before = consultation(client, w, a)
    assert before["plan"] is None
    body = {"version": before["version"] - 1, "fields": {"plan": "Rest"}}
    call(client, "post", f"/ai/outputs/{out['id']}/accept", w["dhead"], 409, json=body)  # stale
    body = {"version": before["version"], "fields": {"chief_complaint": "Fever", "plan": "Rest, edited"}}
    done = call(client, "post", f"/ai/outputs/{out['id']}/accept", w["dhead"], 200, json=body)
    after = consultation(client, w, a)
    assert done["status"] == "accepted"
    assert after["chief_complaint"] == "Sore throat\nFever"
    assert (after["plan"], after["symptoms"], after["diagnoses"]) == ("Rest, edited", None, [])
    again = call(client, "post", f"/ai/outputs/{out['id']}/accept", w["dhead"], 409, json=body)
    assert again["error"]["code"] == "already_decided"


def test_rejecting_clears_the_text_and_a_failed_call_changes_nothing(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    out = note(client, w, a)
    call(client, "post", f"/ai/outputs/{out['id']}/reject", w["dhead"], 204)
    row = db.execute(text("select status, content, input_note from ai_outputs")).one()
    assert tuple(row) == ("rejected", None, None)
    fake.fail = "timeout"
    assert note(client, w, a, 502)["error"]["details"] == {"reason": "timeout"}
    failed = db.execute(text("select content, error_code from ai_outputs where status = 'failed'")).one()
    assert tuple(failed) == (None, "timeout")
    assert consultation(client, w, a)["version"] == 1


def test_withdrawing_consent_clears_drafts_and_stops_requests(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    out = note(client, w, a)
    consent(client, w, False)
    assert call(client, "get", ai(a, "outputs"), w["dhead"], 200) == []
    body = {"version": 1, "fields": {"plan": "Rest"}}
    call(client, "post", f"/ai/outputs/{out['id']}/accept", w["dhead"], 409, json=body)
    assert note(client, w, a, 409)["error"]["code"] == "ai_consent_missing"


def test_lab_values_are_recorded_only_when_a_doctor_accepts(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    report = doctor_upload(client, w, a)
    base = f"/reports/{report['id']}"
    out = call(client, "post", f"{base}/ai/extraction", w["dhead"], 201)
    assert fake.calls[0].file.content_type == "application/pdf"
    assert fake.calls[0].file.data.startswith(b"%PDF-")
    assert [v["uncertain"] for v in out["content"]["values"]] == [False, True]
    assert call(client, "get", base, w["dhead"], 200)["results"] == []
    accept = f"/ai/outputs/{out['id']}/accept"
    hb = {"index": 0, "name": "Haemoglobin", "value": "10.1", "unit": "g/dL", "ref_low": 12, "ref_high": 16}
    unsure = {"index": 1, "name": "Platelets", "value": "150"}
    r = call(client, "post", accept, w["dhead"], 422, json={"results": [hb, unsure]})
    assert r["error"]["code"] == "needs_verification"
    call(client, "post", accept, w["dhead"], 422, json={"results": [{**hb, "index": 7}]})
    call(client, "post", accept, w["dhead"], 200, json={"results": [hb, {**unsure, "verified": True}]})
    saved = call(client, "get", base, w["dhead"], 200)["results"]
    assert sorted((x["name"], x["value"], x["flag"]) for x in saved) == [
        ("Haemoglobin", "10.1", "low"),
        ("Platelets", "150", None),
    ]


def test_logs_carry_no_patient_text(client, two_tenants, db, fake):
    lines: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: lines.append(record.getMessage())  # type: ignore[method-assign]
    logger = logging.getLogger("mediflow.ai")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        w, a = ready(client, two_tenants, db)
        note(client, w, a, notes="very-private-symptom for three days")
    finally:
        logger.removeHandler(handler)
    said = "\n".join(lines)
    assert "outcome=draft" in said
    assert "very-private-symptom" not in said and "Cough" not in said


# ---------------- the real adapter, against a stand-in client ----------------


def _adapter(result):
    seen = {}

    class Responses:
        def parse(self, **kw):
            seen.update(kw)
            return result

    return providers.OpenAIProvider("unused", "m", client=SimpleNamespace(responses=Responses())), seen


def test_the_adapter_does_not_store_and_sends_files_inline():
    answer = SummaryAnswer(points=[], missing_or_conflicting=[])
    usage = SimpleNamespace(input_tokens=5, output_tokens=2)
    provider, seen = _adapter(
        SimpleNamespace(status="completed", output_parsed=answer, model="m-1", usage=usage)
    )
    reply = provider.ask("do", "text", providers.File("image/png", b"abc"), SummaryAnswer)
    assert (reply.model, reply.input_tokens, seen["store"], seen["instructions"]) == ("m-1", 5, False, "do")
    part = seen["input"][0]["content"][1]
    assert part["type"] == "input_image" and part["image_url"].startswith("data:image/png;base64,")
    assert "abc" not in json.dumps(seen["input"])


@pytest.mark.parametrize("status,parsed", [("incomplete", None), ("completed", None)])
def test_the_adapter_refuses_an_unusable_answer(status, parsed):
    provider, _ = _adapter(SimpleNamespace(status=status, output_parsed=parsed, model="m", usage=None))
    with pytest.raises(providers.ProviderError) as e:
        provider.ask("do", "text", None, SummaryAnswer)
    assert e.value.code == "unusable_answer"


def test_a_doctor_who_lost_access_cannot_accept_a_draft(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    out = note(client, w, a)
    db.execute(text("update doctor_clinics set status = 'inactive'"))
    db.commit()
    body = {"version": 1, "fields": {"plan": "Rest"}}
    call(client, "post", f"/ai/outputs/{out['id']}/accept", w["dhead"], 403, json=body)
    assert db.execute(text("select status from ai_outputs")).scalar() == "draft"


def test_the_adapter_turns_any_sdk_error_into_a_safe_code():
    class Responses:
        def parse(self, **kw):
            raise openai.OpenAIError("something with patient text")

    provider = providers.OpenAIProvider("unused", "m", client=SimpleNamespace(responses=Responses()))
    with pytest.raises(providers.ProviderError) as e:
        provider.ask("do", "text", None, SummaryAnswer)
    assert e.value.code == "provider_error"


def test_record_numbers_are_not_shown_in_summary_text():
    known = {"R1": SimpleNamespace(date="2026-03-02"), "R2": SimpleNamespace(date="2026-05-10")}
    assert service._without_refs("R1: Penicillin allergy.", known) == "Penicillin allergy."
    assert service._without_refs("R1, R2: R2 has no reason.", known) == "the 2026-05-10 record has no reason."
    assert service._without_refs("Vitamin R9 study", known) == "Vitamin R9 study"


def assist(client, w, expect=200, **body):
    return call(client, "post", f"/me/patients/{w['profile']['id']}/assistant", w["pat"], expect, json=body)


def test_assistant_topics_work_without_any_ai(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    out = assist(client, w, topic="appointment")
    assert out["for_name"].startswith(w["profile"]["first_name"])
    assert out["replies"][0]["link"] == "/my/appointments" and len(out["replies"][0]["items"]) == 1
    for topic in ("prescription", "report", "bill", "medical", "urgent", "other"):
        assert assist(client, w, topic=topic)["replies"][0]["topic"] == topic
    assert assist(client, w, 503, question="when is my visit?")["error"]["code"] == "ai_unavailable"
    assist(client, w, 422)
    assist(client, w, 422, question="hello", topic="bill")


def test_typed_question_needs_consent_and_sends_no_names_or_records(client, two_tenants, db, fake):
    w, a = in_room(client, two_tenants, db)
    path = f"/me/patients/{w['profile']['id']}/assistant"
    assert assist(client, w, 409, question="when is it?")["error"]["code"] == "ai_consent_missing"
    switch(client, w)
    consent(client, w)
    assert call(client, "get", path, w["pat"], 200)["typed_questions"] is True
    first = w["profile"]["first_name"]
    fake.answers[TopicAnswer] = TopicAnswer(topics=["appointment", "medical", "urgent", "appointment"])
    out = assist(client, w, question=f"{first} has chest pain, mail me at a@b.co")
    assert [r["topic"] for r in out["replies"]] == ["urgent", "medical", "appointment"]
    sent = fake.calls[-1].text
    assert first not in sent and "a@b.co" not in sent and a["reference"] not in sent
    assert db.execute(text("select count(*) from audit_events where action = 'ai.assistant'")).scalar() == 1
    switch(client, w, False)
    assert assist(client, w, 409, question="when is it?")["error"]["code"] == "ai_consent_missing"


def test_typed_questions_are_limited_and_failures_still_count(client, two_tenants, db, fake, monkeypatch):
    w, _ = ready(client, two_tenants, db)
    monkeypatch.setattr(assistant, "HOURLY_LIMIT", 2)
    fake.fail = "timeout"
    assert assist(client, w, 502, question="where is my bill?")["error"]["code"] == "ai_failed"
    fake.fail = None
    assist(client, w, question="where is my bill?")
    assert assist(client, w, 429, question="where is my bill?")["error"]["code"] == "too_many_questions"
    assist(client, w, topic="bill")  # topics are never limited


def test_assistant_is_only_for_your_own_profiles(client, two_tenants, db):
    w, _ = in_room(client, two_tenants, db)
    other, _ = register_patient(client, email="asker@example.test", phone="9000000099")
    path = f"/me/patients/{w['profile']['id']}/assistant"
    call(client, "post", path, other, 404, json={"topic": "bill"})
    call(client, "get", path, other, 404)
    call(client, "post", path, w["dhead"], 403, json={"topic": "bill"})


def test_a_parents_consent_ends_when_the_child_turns_18(client, two_tenants, db, fake):
    w, a = ready(client, two_tenants, db)
    db.execute(
        text("update patients set relationship = 'child', date_of_birth = '2000-01-01' where id = :id"),
        {"id": w["profile"]["id"]},
    )
    db.commit()
    assert summary(client, w, a, 409)["error"]["code"] == "ai_consent_missing"
    assert assist(client, w, 409, question="where is my bill?")["error"]["code"] == "ai_consent_missing"
    assert assist(client, w, topic="report")["replies"][0]["items"] == []
    assert fake.calls == []
