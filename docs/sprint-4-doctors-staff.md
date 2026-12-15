# Sprint 4: doctor and staff management

## Model
- `doctor_profiles`: one per doctor user (tenant-scoped): qualifications, experience, bio, registration
  (council, number, year; unique per tenant), verification status
  (`unverified -> pending -> verified | rejected`), photo.
- `doctor_specializations`: many per doctor, at most one primary.
- `specializations`: platform catalogue (`tenant_id` NULL, seeded, managed by the super admin) plus tenant-specific
  entries; one level of sub-specialisation; names unique case-insensitively.
- `doctor_clinics`: the doctor-at-clinic association: status, department, consultation and follow-up fee,
  follow-up window, consultation types (in person / teleconsultation), slot duration, "requires approval".
  **An active association is the only thing that grants the doctor access to that clinic**: their `doctor`
  membership is rebuilt from the active associations on every change, so deactivating one removes access
  immediately.
- `departments`: per-clinic services/departments, optionally linked from an association.
- `doctor_documents`: verification documents and the photo. Files live behind `app/core/storage.py`
  (local disk now, S3-compatible later) under random keys that are never exposed.

## Access rules
- Managing doctors (create, edit others, fees, associations, verification) needs `doctor:manage`, held only by
  tenant-wide clinic admins.
- Everyone else sees a **public view** (name, qualifications, specialisations, verified flag, fee/settings for clinics in
  their own scope). Registration details, contact details, verification notes and documents are visible only to admins
  and to the doctor themself.
- A doctor cannot verify themselves, change their own fees or associations, or read a colleague's documents.
- Doctors/clinics/documents of another tenant, or outside the caller's scope, answer 404.
- Changing registration details voids an existing verification.
- Doctor role cannot be assigned through `PUT /users/{id}/roles`; it is managed through doctor associations.
  `POST /users` with role `doctor` still works and creates a profile with default settings.

## Files
Only JPEG, PNG and PDF are accepted (photos: JPEG/PNG), 5 MB max. The content signature decides the type, not the client's
claim. Filenames are sanitised, downloads are `attachment` with `nosniff` and `no-store`, and every download is authorised.
Docker Compose stores uploads in the `uploads` volume.

## Staff
`GET /staff` lists clinic admins and receptionists (filter by role, clinic, status). Staff have phone and designation.
`GET /users/{id}/history` returns the administrative changes recorded for a user. Permissions remain role based; per-user
custom permissions are intentionally not built.

## Assumptions to confirm
- A doctor works within **one tenant** (several clinics); a doctor in two separate organisations needs two accounts.
- Fees are a single consultation fee and follow-up fee per clinic (INR); per-type pricing can come with billing (Sprint 14).
- Doctor verification is done by the clinic admin from uploaded documents; there is no external council lookup.
- Existing users with a doctor role are backfilled with profiles and associations by the migration.
