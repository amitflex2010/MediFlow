# Clinic and health analytics (Sprint 16)

## Intent
Clinic admins see how the clinic is running and what it collected; doctors see their workload and their patients'
readings over time. Figures match the records they come from.

## Approaches
1. **Calculate from the live tables on request** (chosen): always reconciles, nothing to keep in step.
2. Nightly summary tables: faster at large volume, but can disagree with the records.
3. A separate BI tool: powerful, another service, and tenant permissions would have to be rebuilt in it.

## Decisions
- Clinic admin: appointment figures and money. Doctor: own workload, no money. Reception: none.
- Doctor trend view inside a visit, following record-sharing consent; reads are audited.
- Threshold limits (approved by the user): set per clinic by an admin, none preset, seen only by doctors, compared
  only in the same unit, worded as for review, audited, no notifications. BP systolic and diastolic, weight, BMI,
  fasting glucose and HbA1c above or below; total cholesterol, LDL, triglycerides above; HDL below.
- Review list on the doctor dashboard: patients seen in the past 90 days whose latest reading in that time is
  outside the clinic's limit.
- Date ranges up to 366 days; CSV export; PDF through the browser's print.
- Each figure states how it is calculated. Follow-up done: a completed visit with that doctor after the
  prescription, no later than 14 days after the due date; counted once that window has closed.

## Not included
Age or sex specific limits, per-doctor limits, alerts, PDF report files, cross-clinic comparison.
