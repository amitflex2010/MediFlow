# Sprint 17 — AI-assisted workflows

Three doctor tools, all producing drafts: a history summary and a rough-notes sorter on the consultation
screen, and "Read values with AI" on a report.

## Switching it on
1. Put your key in `.env` as `OPENAI_API_KEY=...`, then `docker compose up -d backend` (a plain restart does
   not reread `.env`). `OPENAI_MODEL` overrides the default, `gpt-6.2-sol`.
2. A clinic admin switches **AI assistance** on for the clinic (Clinics screen).
3. The patient or guardian allows it (Record sharing → AI assistance).

Without a key, or with either switch off, the panels say why and everything else works as before.

## What is sent to OpenAI
- **Summary:** age, sex and the dated record entries the doctor may already see.
- **Note sorter:** age, sex and the rough notes.
- **Report reading:** the whole file, including any name printed on it.

In text, e-mail addresses, long numbers and the patient's own name are replaced. This is best effort: a
nickname, a relative's name or an address can still get through. Requests are sent with `store: false`; OpenAI's
own retention and abuse-monitoring terms still apply. **Confirm your legal basis and OpenAI's data terms before
using real patient data.**

## Safeguards
- Only the treating doctor, through the same access and sharing checks as the screens.
- Nothing reaches the record until the doctor accepts; accepted note text is added, never replaced.
- Summary points without a real record behind them are dropped. A summary is hidden once anything it was made
  from is no longer shared.
- Uncertain report values cannot be recorded without "I checked this against the report".
- No diagnoses or prescriptions are produced.

## Retention
`ai_outputs` keeps one row per request: kind, prompt version, model, requester, tokens, latency and outcome.
Discarding, or withdrawing consent, clears the draft text. Accepted drafts stay with the record. There is no
automatic expiry yet.

## Patient assistant
Patient → **Assistant**. Topic buttons (appointments, prescriptions, reports, bills) need no AI. A typed question
is sent, with e-mail addresses, long numbers and family names replaced, only to pick a topic; the model never
writes the answer. It needs the patient's consent at a clinic with AI on, is limited to 20 an hour, and the
question is not stored. `python -m evals.ai_eval --yes --assistant` checks the sorting with six paid calls.

## Evaluation
`backend/tests/test_ai.py` checks the guardrails with a stand-in model. `python -m evals.ai_eval --yes` (from
`backend/`, with a key) makes three paid calls on synthetic data; run it after changing a prompt or model.

## Not included
Medical answers or conversation in the patient assistant, any automatic AI task, and usage limits per clinic or per user.
