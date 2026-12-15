# Sprint 10: prescription management

## Medicine catalogue
`GET /medicines?q=` (doctors, admins), `POST /medicines`, `PATCH /medicines/{id}` (clinic admin for the organisation's own
entries; super admin for the platform list). A small starter list of common generic medicines is seeded; clinics add their
own (brand, strength, form, route) and switch entries on or off. Inactive entries cannot be prescribed but stay on
existing prescriptions. Doctors cannot browse without a query, and can always type a medicine that is not listed.
The catalogue is a search aid; being listed is not a recommendation (the screens say so).

## Lifecycle
`draft -> reviewed -> issued`, then `superseded` when an amendment is issued, or `discarded` for an unissued draft.
- `POST /appointments/{id}/prescription` creates a draft from the consultation (idempotent). A prescription is tied to the
  patient, doctor, clinic, consultation and appointment, and shares a reference `RX-XXXX-XXXX` across revisions.
- Content: any number of medicines (dose, frequency, duration in days, route, before/after food, extra instructions,
  start/end dates), non-medication advice and a follow-up note/date. A prescription with only advice is valid.
- **Any edit returns a reviewed prescription to draft**, so what is issued is always what was reviewed.
- **Issue** needs: reviewed state, a finalized consultation, the current `version`, and a verified doctor (with a
  registration number) who is still active at the clinic. Otherwise 403/409 with a reason.
- **Warnings:** a medicine whose name matches a recorded or patient-reported allergy, or a medicine listed twice, produces
  a warning. Issuing then needs `acknowledge_warnings`, and the acknowledged messages are stored in the history. This is a
  name match to prompt the doctor; it is not drug-interaction or allergy-class checking.
- Saves use optimistic versions (`409 stale_version`).

## Issued prescriptions are frozen, amendments keep history
- API: edits, discards and re-issue are refused. Database: a trigger rejects any change to an issued prescription, its
  medicines or its history (the only allowed changes are being marked superseded, and the patient's first-view timestamp).
- **Amend** (`POST /prescriptions/{id}/amend`, reason required) copies the issued content into a new draft revision with
  the same reference. The earlier revision stays issued, and valid, until the new one is issued; then it becomes
  `superseded` in the same transaction. Only one draft and one issued revision can exist per consultation (unique indexes).
- The exact issued content is stored as a snapshot with its SHA-256. Every step (created, saved, reviewed, issued,
  amended, superseded, discarded) is an append-only event and the key ones are in the audit log.

## Document
`GET /prescriptions/{id}/pdf` (doctor) and `GET /me/prescriptions/{id}/pdf` (patient). Clinic name, address, phone and
email, doctor name, qualifications and registration, patient, consultation date, medicines, advice, follow-up, reference,
revision, issue time and an integrity code. It is drawn **from the issued snapshot**, not live data, so later changes to the
clinic, doctor or catalogue cannot alter it; superseded revisions carry a "superseded" banner. Downloads are audited and sent
`no-store`. Signature is an electronic issue statement by the logged-in treating doctor, not a certified digital signature.
**Fonts:** the PDF embeds Noto Sans (`backend/app/assets/fonts`, SIL OFL licence) and shapes text with HarfBuzz, so
Latin, Devanagari, Bengali, Tamil, Telugu, Kannada, Malayalam, Gujarati, Gurmukhi and Oriya print correctly. Other
characters (for example Urdu or emoji) print as `?`. Copying or searching Indic text inside the PDF may not return
the exact characters, although the printed page is right.

## Patient access
`/me/patients/{id}/prescriptions`, `/me/prescriptions/{id}`: only issued or superseded prescriptions of profiles the
account owns (self or dependants); anyone else gets 404. Drafts are never visible. The list marks unseen prescriptions as
new. The first view is recorded and audited.

## Chart and access
Issued prescriptions appear in the chart ("Previous prescriptions") with source, author and date, under the Sprint 8
consent rules. New permissions: `prescription:write` (doctors only) and `medicine:manage` (clinic and super admins).
Receptionists and admins cannot read or write prescriptions.

## Assumptions to confirm
- **Notification on issue:** there is no notification framework until Sprint 15, so the patient sees a "New" marker and the
  issue is audited; a real notification is added then.
- Receptionists cannot print prescriptions for patients at the desk (they hold no clinical permissions). Say if they should.
- Prescription review is a deliberate extra step by the same doctor, not a second person's approval.
- Allergy matching is by name only (see above).
- One prescription per consultation; a second, separate one would need a new consultation or an amendment.
