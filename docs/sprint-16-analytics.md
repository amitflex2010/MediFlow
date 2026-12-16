# Sprint 16: clinic and health analytics

Design: `docs/superpowers/specs/2026-12-16-analytics-design.md`. Figures are calculated from the live records.

## Who sees what
| | Clinic admin | Doctor |
|---|---|---|
| Appointment figures and money, CSV export | yes | |
| Own workload, follow-ups coming due, CSV export | | yes |
| Set reading limits | yes | |
| Patient trends inside a visit, flags, review list | | yes |

Reception has no access. Patients keep their Health trends page, without flags.

## Calculation rules
Each figure on screen carries its rule. Dates are the clinic's. In short:
- No-show rate: no-shows ÷ (no-shows + attended). Cancellation rate: cancelled ÷ all bookings.
- Wait: check-in to consultation start. Consultation: start to the visit being marked completed.
- Follow-up done: a completed visit with that doctor, no later than 14 days after the due date.
- Collections match the billing day summary. Billed excludes cancelled invoices.
- A doctor with several specialisations is counted under the primary one.

## Reading limits
Set per clinic; none are preset. Compared only when units match exactly (ignoring case and spaces). A flag is for
review, not a diagnosis, and sends nothing. Other clinics' readings appear only with the patient's sharing consent.

## Not included
Age or sex specific limits, alerts, generated PDF files (use the browser's print), cross-clinic comparison.
