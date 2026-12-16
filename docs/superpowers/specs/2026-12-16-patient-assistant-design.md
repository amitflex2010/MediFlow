# Patient assistant (safer version) — design

Approved: "implement the safer version of the assistant on patient own data".

## Rules
- The model only sorts a typed question into topics: appointment, prescription, report, bill, medical,
  urgent, other. **It never writes anything the patient reads.** Answers are fixed text plus the chosen
  profile's own data, through the same access rules as the home page.
- Topic buttons work without any AI, key or consent.
- A typed question needs a configured provider and the patient's AI consent at a clinic that has AI switched
  on. Only the redacted question is sent; no records.
- 20 typed questions per account per hour (429 `too_many_questions`).
- The question is not stored. An audit event records that one was asked.
- Emergency advice is always on screen; an `urgent` topic repeats it first.
- The answer names whose profile it is about.

## API
- `GET /me/patients/{id}/assistant` → `{typed_questions, reason}`
- `POST /me/patients/{id}/assistant` `{question}` or `{topic}` → `{for_name, replies[{topic, text, items, link}]}`

## Not included
Conversation history, booking or cancelling from the assistant, messaging a clinic, medical answers.
