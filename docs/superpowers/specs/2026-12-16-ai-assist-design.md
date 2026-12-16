# Sprint 17: AI-assisted workflows — design

Approved by the user on 2026-12-16: clinic switch **and** patient consent, OpenAI as provider.

## Intent
Save doctors reading and typing time without letting a model decide anything.

## Scope
In: AI foundation, medical history summary, consultation note drafting, lab report value extraction, guardrails
and tests. Out (later): patient-facing assistant; agents or tool use; automatic running of any AI task.

## Approaches
1. **One request per task, context gathered by the app (chosen).** Small, testable, access rules stay in code.
2. An agent that queries records itself: harder to limit and test. Rejected.
3. A local model: data stays on the machine, more setup, likely weaker reading of reports. Rejected.

## Rules
- A request runs only if all hold: an API key is set (else 503 `ai_unavailable`), the clinic admin has switched
  AI on (409 `ai_disabled`), and the patient or their guardian has allowed that clinic (409 `ai_consent_missing`).
  Both switches are off by default and audit logged.
- Only the doctor treating the patient may request or decide, through the same access and record-sharing checks
  as the screens. Out-of-scope ids are 404.
- Withdrawing consent stops new requests and clears undecided drafts.
- Everything produced is a draft (`draft` → `accepted` | `rejected`). Rejecting clears the content. Failed calls
  are recorded with no content. Each row keeps kind, prompt version, model, requester, tokens and latency.
- Logs carry ids, tokens and outcome only, never patient text.
- Calls use `store: false`, a 60 second timeout and one retry. No database transaction is held during a call.
- Record text and files are untrusted data: the prompt says to ignore instructions inside them, and the answer
  must fit a fixed schema.

## Data sent
- Summary: age, sex, dated record entries the doctor may see. Name, e-mail addresses and long numbers are replaced in the text
  (best effort); doctor and clinic names are left out.
- Note draft: age, sex and the doctor's rough notes, with the same replacement.
- Extraction: **the report file itself**, which cannot be redacted and normally shows the patient's name.

## Features
- **Summary:** points grouped by heading, each citing the records it came from with dates. Points citing no real
  record are dropped. Lists missing or conflicting information. Accepting means "read and checked"; it changes no
  record.
- **Note draft:** fills only the consultation text fields, never diagnoses or prescriptions. The rough notes are
  kept. Accepting adds the chosen, editable fields after any existing text, under the normal version check;
  finalized consultations are refused.
- **Lab extraction:** name, value, unit, range, and an `uncertain` flag per line. Nothing is recorded until the
  doctor accepts chosen lines, which go through the normal result entry. An uncertain line needs an explicit
  "I checked this against the report".

## Left to the builder
Model is configurable (`OPENAI_MODEL`, default `gpt-6.2-sol`). Offline tests use a stand-in provider. A live
evaluation script is run by hand only, because it costs money.
