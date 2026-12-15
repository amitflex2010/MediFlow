# Sprint 11: laboratory and diagnostic management

## Catalogue
`GET /lab-tests?q=` (doctors, admins), `POST /lab-tests`, `PATCH /lab-tests/{id}` (active flag). Clinic admins manage
their organisation's entries; the super admin manages the platform list. Each entry has a category, kind (`lab` or
`diagnostic`), sample type, description and optional measured values with units and reference ranges.
The seeded platform entries have names and units only: **no reference ranges**, because ranges differ between labs.

## Orders
- `POST /appointments/{id}/lab-orders`: only the treating doctor, during or after the consultation. An order takes
  catalogue tests and/or free-text names, instructions and an external provider, and gets a reference `LAB-XXXX-XXXX`.
- `requested -> collected -> processing -> completed`; steps may be skipped, and any unfinished order can be cancelled
  with a reason. Only the ordering doctor changes status. Every change is kept in an append-only history.
- Uploading a report does not complete an order by itself.

## Report files
PDF, JPEG or PNG up to 5 MB. The type is decided by the file's content, not its name. The same file cannot be added
twice for a patient at a clinic. Files go to private storage and are only served by authorised endpoints
(`Cache-Control: private, no-store`, `nosniff`); views and downloads are audited.

| Who | Upload | Read |
| --- | --- | --- |
| Treating doctor | yes, against an appointment or order | patient's reports at that clinic; other clinics' only with consent |
| Patient | own and dependants', to a clinic they are registered at | own reports and values, not doctor review notes |
| Receptionist, clinic admin | yes, for a patient registered at the clinic | **no** |
| Anyone else | no | no (404 or 403) |

## Structured results
Values are entered by a doctor, as printed: name, value, unit and reference range. A flag copied from the report is
marked `as reported`; otherwise a numeric value is compared with the range and marked `from range`. No range, no flag.
The original file stays attached.

## Review and corrections
- "Reports to review" lists unreviewed reports from the doctor's orders or patients. A review note can be linked to a
  follow-up consultation.
- Nothing is edited or deleted (enforced by database triggers): a wrong value is **voided** and a wrong report is
  **marked as entered in error**, each with a reason. Such a report disappears from the patient and the chart; its file
  is kept.

Reports now appear in the patient chart with their source.

## Not included
Antivirus scanning of uploads, automatic extraction of values from files, lab system integrations and notifications
(Sprint 15).
