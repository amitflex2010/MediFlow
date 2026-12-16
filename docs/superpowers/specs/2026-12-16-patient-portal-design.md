# Sprint 13: patient portal and health dashboard (design)

Approved in conversation on 2026-12-16. Scope: Sprint 13 of `MediFlow_End_to_End_Sprint_Plan.md`.

## Intent
Patients do everything themselves, for their family too, on a phone or a computer.

## Design
- Home: per family member; upcoming and recent appointments, pending actions, recent prescriptions and
  reports, follow-up reminders.
- Find a doctor: filter by specialization, clinic and city; profile with fees; book.
- Appointments: upcoming and past, per family member.
- Health trends: blood pressure, weight, BMI, fasting glucose, HbA1c, cholesterol; date range, units, source.
  Different units are separate series; missing data reads "no readings"; nothing is interpreted.
- Phones: collapsible menu and tables that fit narrow screens.
- Specialization and clinic filters run on the server, because doctor search returns at most 50 doctors.
- A `child` profile aged 18 or over: the account owner can still book, but no longer sees or adds medical
  records and cannot grant new sharing or change the date of birth. Revoking an existing share stays possible.

## Approaches considered
- Trend values matched by result name against a fixed list (chosen) or by a stored catalogue link. A link
  would not say which trend a clinic's own test belongs to, so it adds nothing over the name.
- Age 18: end record access (chosen) or leave it and record the gap.

## Not goals
Patient-recorded readings; moving an adult child to their own login; notifications (Sprint 15).
