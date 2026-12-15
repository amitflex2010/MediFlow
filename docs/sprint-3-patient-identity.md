# Sprint 3: patient identity and registration

## Model
- `patients`: one **global** identity per person (platform patient number `MFP-XXXXXXXX`). `owner_user_id` is the
  account that manages the profile (the patient, or a guardian for dependants); NULL for walk-ins registered by staff.
  `relationship` is to the account holder (`self`, spouse, child, parent, sibling, other); one `self` per account
  (partial unique index).
- `clinic_registrations`: links a patient to a clinic with a clinic-specific number (`<CLINIC_CODE>-000001`), source
  (self/staff) and clinic-specific data. Numbers come from an atomic per-clinic counter (`INSERT .. ON CONFLICT`).
- `otp_challenges`: hashed (HMAC) 6-digit codes, 10 min expiry, 5 attempts, 30 s resend throttle. Delivery is behind
  `app/core/otp.py` (`LogOtpSender` until real SMS/email providers arrive in Sprint 15). Dev responses include the code.
- Each family member is a separate `patients` row, so medical records (later sprints) are independent per person.

## Duplicate rules (`modules/patients/matching.py`)
- **strong**: same mobile + date of birth + first name. Always blocked.
- **ambiguous**: same mobile + dob, or same first/last name + dob. Blocked unless `confirm_distinct=true`.
- Staff get masked candidates (`M**** N***`, birth year, `••••••2233`). Patients never learn anything about profiles
  owned by other accounts; they are only told to contact the clinic.
- Self-registration does not check other accounts (that would leak who is registered); it relies on unique email.

## Access rules
- Staff reach patients only through `/clinics/{id}/patients...`, and only for patients *registered at that clinic*.
  Unknown, other-tenant and out-of-scope clinics all return 404.
- Search: name (3+ chars), patient number, clinic number, or mobile (6+ digits). Results are minimal and masked.
  Wildcards are escaped. Finding someone not yet registered needs exact identifiers (`/lookup`): patient number, or
  mobile and date of birth together.
- Staff may update contact details only (mobile, email, address, emergency contact), not name, dob or gender.
  Health profile and blood group are visible only to roles with `clinical:read` (doctors).
- Audited: patient create/register/update/view/lookup, dependant add, contact verification.

## Assumptions to confirm
- Walk-in patients have no account; claiming a walk-in profile into a new account is not built (needs verified mobile).
- Registering an existing patient at a clinic by patient number or mobile+dob does not require patient consent in
  this sprint; Sprint 12 adds the consent model for sharing records, which governs record access, not registration.
- Guardian rules: the account holder manages all dependants; minors are those under 18.
- Mobile numbers default to India (+91) when 10 digits are entered.
