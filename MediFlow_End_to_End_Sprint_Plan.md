# MediFlow --- End-to-End Product & Sprint Plan

**Product:** MediFlow --- Multi-Tenant Clinic Management SaaS\
**Document type:** Product implementation roadmap\
**Version:** 1.0\
**Planning baseline:** 20 sprints\
**Architecture direction:** Modular monolith, multi-tenant from day one\
**Initial delivery:** Responsive web application

------------------------------------------------------------------------

## 1. Product Vision

MediFlow is a multi-tenant clinic management platform that supports the
complete patient journey: patient registration, doctor discovery,
appointment booking, clinic reception, consultation, prescriptions,
laboratory records, billing, patient health history and analytics.

The platform will support multiple independent clinics. Each clinic can
manage multiple doctors, receptionists and administrative users. Doctors
may work at more than one clinic. Patients have a global identity but
clinic-specific registrations and access-controlled medical records.

The first release focuses on clinic operations and clinical workflows.
AI, advanced automation and ABDM integration are introduced after the
core application works reliably without AI.

## 2. Product Goals

1.  Enable clinics to digitize daily operations.
2.  Allow patients to discover doctors and manage appointments.
3.  Give doctors a focused workspace for consultations and clinical
    documentation.
4.  Give receptionists efficient tools for registration, check-in,
    queues and billing.
5.  Maintain a longitudinal patient medical record with controlled
    sharing.
6.  Provide clinic operational analytics and patient health trends.
7.  Establish a secure, auditable, extensible SaaS foundation.
8.  Add AI assistance and healthcare interoperability without making
    them dependencies for core workflows.

## 3. User Types and Portals

  -----------------------------------------------------------------------
  User type               Primary                 Portal
                          responsibilities        
  ----------------------- ----------------------- -----------------------
  Platform Super Admin    Platform tenants,       Super Admin
                          subscriptions, platform 
                          configuration and       
                          support                 

  Clinic Owner / Clinic   Clinic configuration,   Clinic Admin
  Admin                   branches, doctors,      
                          staff, services, fees   
                          and reports             

  Doctor                  Appointments, patient   Doctor
                          history, consultation,  
                          diagnosis,              
                          prescriptions and lab   
                          orders                  

  Receptionist            Patient registration,   Receptionist
                          appointment booking,    
                          check-in, queue and     
                          billing operations      

  Patient                 Profile, family         Patient
                          members, doctor         
                          discovery,              
                          appointments,           
                          prescriptions and       
                          medical records         

  Lab Staff / Lab Partner Lab order processing    Lab workspace /
  (later scope)           and report publishing,  integration
                          if enabled              
  -----------------------------------------------------------------------

The initial web release should use one React application with role-based
navigation and distinct portal experiences. The underlying APIs and
authorization rules must enforce access independently of the frontend.

## 4. Product and Architecture Principles

-   **Multi-tenant SaaS:** Tenant and clinic boundaries are designed
    into the data model and authorization layer from Sprint 1.
-   **Modular monolith:** Business capabilities are separated into
    modules, but deployed as one backend initially.
-   **Global patient identity:** A patient can register at multiple
    clinics without creating unrelated platform identities.
-   **Clinic-specific context:** Registration, appointments, billing and
    clinical records retain their clinic and creator context.
-   **Consent-based sharing:** Cross-clinic access to medical records is
    explicit, purpose-limited and auditable.
-   **Clinical accountability:** Doctors review and approve diagnoses,
    notes and prescriptions. AI must not independently diagnose or
    prescribe.
-   **Auditability:** Sensitive access and clinical record changes are
    logged.
-   **API-first:** Frontend, future mobile applications and integrations
    use documented APIs.
-   **Privacy by design:** Collect only required data, define retention
    and access policies, and implement appropriate safeguards.
-   **No AI dependency:** Core clinic and patient workflows remain fully
    usable when AI services are unavailable.

## 5. High-Level Technology Direction

  -----------------------------------------------------------------------
  Layer                               Proposed technology
  ----------------------------------- -----------------------------------
  Frontend                            React + TypeScript

  UI styling                          CSS Modules / standard CSS and
                                      reusable design system

  Backend                             Python + FastAPI

  Database                            PostgreSQL

  ORM and migrations                  SQLAlchemy + Alembic

  Authentication                      Secure login, short-lived access
                                      tokens and refresh/session
                                      management

  Authorization                       RBAC plus tenant, clinic and
                                      resource-level checks

  Cache / coordination                Redis

  Background processing               Celery or an equivalent task worker

  File storage                        S3-compatible object storage

  PDF generation                      Server-side PDF generation

  Workflow automation                 n8n, introduced after core
                                      workflows

  AI orchestration                    LangGraph, introduced in the AI
                                      phase

  Tool integration                    MCP, introduced in the
                                      AI/automation phase

  Containers                          Docker Compose for local
                                      development

  Testing                             Pytest, API integration tests and
                                      Playwright

  API documentation                   OpenAPI / Swagger
  -----------------------------------------------------------------------

Technology choices can be confirmed in Sprint 1. This roadmap describes
product capabilities, not implementation code.

## 6. Sprint Summary

  --------------------------------------------------------------------------
  Sprint                  Name                    Primary outcome
  ----------------------- ----------------------- --------------------------
  1                       Foundation and          Running application
                          Engineering Setup       foundation, environments
                                                  and engineering standards

  2                       Tenant, Clinic and      Clinics, branches, users,
                          Access Management       roles and tenant isolation

  3                       Patient Identity and    Patient profiles, family
                          Registration            profiles and clinic
                                                  registration

  4                       Doctor and Staff        Doctor profiles,
                          Management              specializations, clinic
                                                  associations and staff

  5                       Scheduling and          Doctor schedules, leave,
                          Availability Engine     slots and conflict
                                                  prevention

  6                       Appointment Lifecycle   Patient and receptionist
                                                  booking, changes and
                                                  appointment status flow

  7                       Receptionist Operations Check-in, waiting queue
                                                  and front-desk dashboard

  8                       Doctor Workspace and    Doctor dashboard,
                          Patient Context         appointment list and
                                                  patient chart

  9                       Consultation and        Vitals, symptoms,
                          Clinical Documentation  examination, diagnosis and
                                                  consultation notes

  10                      Prescription Management Medicine catalogue,
                                                  prescriptions, approval
                                                  and PDF

  11                      Laboratory and          Test catalogue, orders,
                          Diagnostic Management   report uploads and
                                                  structured results

  12                      Medical Records and     Unified longitudinal
                          Patient Timeline        record and controlled
                                                  sharing

  13                      Patient Portal and      Patient-facing records,
                          Health Dashboard        appointment history and
                                                  health trends

  14                      Billing and Payments    Invoices, payments,
                                                  receipts, refunds and
                                                  reconciliation basics

  15                      Notifications and       Email/SMS/WhatsApp-ready
                          Reminders               notification workflows

  16                      Clinic and Health       Clinic KPIs and
                          Analytics               descriptive patient health
                                                  analytics

  17                      AI-Assisted Workflows   Doctor-reviewed summaries,
                                                  report extraction and
                                                  documentation assistance

  18                      Workflow Automation and n8n workflows and
                          MCP                     controlled tool
                                                  integrations

  19                      ABDM and                Interoperability
                          Interoperability        foundations and scoped
                          Readiness               ABDM integration

  20                      End-to-End Validation   Full workflow validation,
                          and Release Readiness   security checks and
                                                  release candidate
  --------------------------------------------------------------------------

------------------------------------------------------------------------

# 7. Detailed Sprint Plan

## Sprint 1 --- Foundation and Engineering Setup

### Objective

Establish the application foundation so that subsequent modules can be
delivered consistently and tested locally.

### Features and scope

**Product foundation** - Confirm product terminology and core user
journeys. - Establish the initial application navigation and portal
boundaries. - Define module ownership and backend domain boundaries. -
Define common status, timestamp and identifier conventions.

**Frontend foundation** - React and TypeScript application. - Shared
application shell and responsive layout. - Login and unauthenticated
route structure. - Role-aware navigation placeholder. - Reusable form,
table, modal, alert and loading components. - Standard error,
empty-state and loading-state patterns.

**Backend foundation** - FastAPI application structure. - Health-check
and readiness endpoints. - Configuration and environment management. -
Database connection and session management. - SQLAlchemy and Alembic
setup. - Centralized request validation and error handling. - OpenAPI
documentation.

**Local development** - Docker Compose for frontend, backend and
PostgreSQL. - Redis service if required by the selected
background-processing design. - Environment variable templates and local
setup guide. - Persistent development database volume. - Consistent
startup, shutdown and reset procedures.

**Engineering quality** - Formatting, linting and type-checking
standards. - Pytest baseline. - Frontend test baseline. - Structured
application logging. - Git branching and pull-request conventions. -
Initial CI checks for build, lint and tests.

### Deliverables

-   Running frontend and backend.
-   Docker Compose development environment.
-   Initial database migration.
-   Health-check endpoint.
-   API documentation.
-   Developer setup and contribution guide.

### Acceptance criteria

-   A new developer can start the application using the documented setup
    process.
-   Frontend can call the backend successfully.
-   Backend can connect to PostgreSQL.
-   Database migrations can be applied from a clean database.
-   Health and readiness endpoints return expected results.
-   Automated baseline tests run successfully.
-   No secrets are committed to source control.

### Dependencies

None.

------------------------------------------------------------------------

## Sprint 2 --- Tenant, Clinic and Access Management

### Objective

Implement the multi-tenant foundation and secure access model.

### Features and scope

**Platform tenant management** - Create and manage tenant records. -
Tenant status: active, suspended and inactive. - Tenant-level
configuration and metadata. - Platform Super Admin access. - Tenant
onboarding foundation.

**Clinic management** - Create a clinic under a tenant. - Clinic name,
address, contact information and identifiers. - Clinic operating hours
and time zone. - Clinic status and basic configuration. - Support
multiple branches under a clinic or tenant according to the finalized
business model.

**User and authentication management** - User account creation and
activation. - Login and logout. - Password hashing and password reset
foundation. - Access token and refresh/session lifecycle. - Account
lockout or throttling for repeated failed attempts. - User status and
session revocation.

**Roles and permissions** - Platform Super Admin. - Clinic Owner /
Admin. - Doctor. - Receptionist. - Patient. - Permission catalogue and
role assignment. - Backend authorization checks.

**Tenant isolation** - Tenant context resolution for authenticated
requests. - Clinic membership and access checks. - Tenant-scoped
database queries. - Cross-tenant access denial tests. - Audit events for
administrative access and changes.

### Deliverables

-   Tenant and clinic administration.
-   User authentication.
-   Role and permission foundation.
-   Tenant-aware API and data-access patterns.
-   Initial audit trail.

### Acceptance criteria

-   Platform admin can create and manage tenants and clinics.
-   Clinic admin can access only authorized clinic data.
-   Users cannot access another tenant's resources by changing
    identifiers.
-   Roles and permissions are enforced by backend APIs.
-   Suspended users and tenants cannot perform normal authenticated
    operations.
-   Authentication and authorization tests cover positive and negative
    cases.

### Dependencies

Sprint 1.

------------------------------------------------------------------------

## Sprint 3 --- Patient Identity and Registration

### Objective

Create a patient identity model that supports registration at multiple
clinics and family profiles.

### Features and scope

**Patient registration** - Patient self-registration. - Mobile number
and email capture. - Verification-ready OTP flow; actual SMS/email
provider can be configured separately. - Patient login and profile
completion. - Unique platform patient identifier. - Duplicate detection
using configured matching rules.

**Patient profile** - Name, date of birth, gender and contact
information. - Address and emergency contact. - Blood group, where
provided. - Basic health profile fields. - Profile update and
verification status.

**Family profiles** - Add a dependent or family member. - Record
relationship to the primary account holder. - Maintain separate identity
and medical history for each family member. - Guardian-managed access
for minors and dependents. - Switch active patient profile in the
patient portal.

**Clinic registration** - Register an existing global patient with a
clinic. - Create clinic-specific patient number. - Capture
clinic-specific registration information. - Preserve global identity
while keeping clinic relationships separate.

**Patient search** - Search by patient ID, name, mobile number or
configured identifiers. - Avoid exposing sensitive details in search
results. - Permission-controlled patient lookup for clinic staff.

### Deliverables

-   Patient registration and profile screens.
-   Family member management.
-   Global patient identity and clinic registration.
-   Patient search APIs and UI.

### Acceptance criteria

-   A patient can register and maintain a profile.
-   A patient can add and switch between permitted family profiles.
-   The same patient can be associated with more than one clinic without
    duplicate global identities.
-   Clinic staff can search only within authorized clinic context.
-   Duplicate and ambiguous patient matches are handled safely.
-   Family members have independent medical records.

### Dependencies

Sprints 1 and 2.

------------------------------------------------------------------------

## Sprint 4 --- Doctor and Staff Management

### Objective

Enable clinics to onboard doctors and staff and configure their
professional and clinic associations.

### Features and scope

**Doctor profiles** - Doctor identity and contact information. -
Qualifications and experience. - Specializations and
sub-specializations. - Professional registration details. - Profile
photo and biography. - Consultation types and fees. - Verification
status and supporting documents.

**Doctor-clinic association** - Associate one doctor with multiple
clinics. - Associate multiple doctors with one clinic. - Configure
clinic-specific consultation fee and appointment settings. - Configure
doctor status at each clinic. - Prevent access to clinics without an
active association.

**Specialization catalogue** - Manage common specializations. - Search
and filter doctors by specialization. - Support clinic-specific services
or departments.

**Staff management** - Add receptionists and clinic administrators. -
Assign staff to one or more clinics. - Activate, deactivate and update
staff. - Assign role and permissions. - Record administrative changes.

### Deliverables

-   Doctor management screens and APIs.
-   Specialization catalogue.
-   Doctor-clinic association management.
-   Staff management.

### Acceptance criteria

-   A clinic admin can add and manage doctors and staff.
-   A doctor can be associated with multiple clinics.
-   Clinic-specific doctor configuration is maintained independently.
-   Doctor credentials and verification status are visible to authorized
    admins.
-   A doctor or staff member cannot access an unassociated clinic.

### Dependencies

Sprints 1 and 2. Patient identity is useful for end-to-end testing but
not a hard dependency.

------------------------------------------------------------------------

## Sprint 5 --- Scheduling and Availability Engine

### Objective

Build a reliable scheduling engine that calculates bookable slots and
prevents conflicting appointments.

### Features and scope

**Doctor working schedules** - Configure working days. - Configure start
and end times. - Configure consultation duration. - Configure breaks and
non-bookable intervals. - Configure different schedules by clinic. -
Support effective dates for schedule changes.

**Leave and exceptions** - Doctor leave. - Holidays and clinic
closures. - One-time schedule overrides. - Blocked slots. - Emergency
unavailability.

**Slot generation** - Generate slots from schedule and appointment
duration. - Apply clinic-specific rules. - Apply appointment-type
rules. - Account for existing appointments and blocked slots. - Display
availability by date and doctor.

**Conflict prevention** - Prevent overlapping bookings for the same
doctor. - Prevent double booking across clinics where schedules
overlap. - Protect concurrent booking attempts using database-level
transaction and constraint strategies. - Handle slot expiry and stale
availability.

**Operational controls** - Configure booking window. - Configure minimum
notice period. - Configure cancellation and rescheduling cut-off. -
Configure buffer time where required.

### Deliverables

-   Doctor schedule management.
-   Leave and holiday management.
-   Availability and slot APIs.
-   Slot generation and conflict prevention.

### Acceptance criteria

-   Clinic admin or authorized doctor can configure schedules.
-   Patients and receptionists see only valid available slots.
-   Leave and blocked time are excluded from availability.
-   Concurrent attempts cannot successfully reserve the same slot.
-   A doctor's overlapping clinic schedules are detected and prevented.
-   Schedule changes do not silently corrupt existing confirmed
    appointments.

### Dependencies

Sprints 2 and 4.

------------------------------------------------------------------------

## Sprint 6 --- Appointment Lifecycle

### Objective

Deliver the complete appointment booking and management workflow.

### Features and scope

**Doctor discovery** - Search clinics. - Search doctors by name and
specialization. - Filter by clinic and location. - View doctor profile,
consultation fee and availability. - View appointment types.

**Patient appointment booking** - Select patient or family member. -
Select clinic, doctor and appointment type. - Select available date and
slot. - Enter reason for visit and optional symptoms. - Confirm
appointment. - Generate appointment reference number.

**Receptionist appointment booking** - Book for a new or existing
patient. - Book walk-in appointments. - Select doctor and valid slot. -
Record booking source.

**Appointment management** - View upcoming and past appointments. -
Cancel appointment with reason. - Reschedule appointment. - Confirm or
reject requests where clinic policy requires it. - Appointment status
history. - Prevent invalid status transitions.

**Appointment lifecycle** - Requested. - Confirmed. - Checked In. -
Waiting. - In Consultation. - Completed. - Cancelled. - No Show.

**Operational views** - Patient appointment history. - Doctor
appointment calendar/list. - Clinic appointment list. - Filters by date,
doctor, status and appointment type.

### Deliverables

-   Patient booking journey.
-   Receptionist booking journey.
-   Appointment management screens.
-   Appointment lifecycle APIs and status history.

### Acceptance criteria

-   Patient can book an available appointment for self or an authorized
    dependent.
-   Receptionist can book for a patient.
-   Booking cannot bypass availability and conflict rules.
-   Cancellation and rescheduling follow clinic policy.
-   Status changes are validated and recorded.
-   Appointment information is visible only to authorized users.

### Dependencies

Sprints 3, 4 and 5.

------------------------------------------------------------------------

## Sprint 7 --- Receptionist Operations

### Objective

Provide a front-desk workspace for daily patient and appointment
operations.

### Features and scope

**Receptionist dashboard** - Today's appointment count. - Upcoming
appointments. - Checked-in patients. - Waiting patients. - Completed,
cancelled and no-show counts. - Doctor-wise daily schedule.

**Patient operations** - Quick patient search. - Register a walk-in
patient. - Complete missing registration information. - Verify patient
contact details. - View clinic-specific patient history and appointment
history.

**Check-in** - Check in a scheduled patient. - Validate appointment and
clinic. - Record arrival time. - Handle early and late arrivals. -
Handle walk-in patients. - Cancel or reverse check-in with reason and
audit history.

**Queue management** - Doctor-wise waiting queue. - Queue number or
sequence. - Waiting, called, in-consultation and completed states. -
Doctor can call the next patient. - Receptionist can view queue
progress. - Handle priority cases through an authorized, auditable
process.

**Front-desk communication** - Display appointment status. - Record
operational notes. - Notify patient of check-in and queue status through
the notification framework when available.

### Deliverables

-   Receptionist dashboard.
-   Patient check-in workflow.
-   Doctor-wise queue management.
-   Walk-in handling.

### Acceptance criteria

-   Receptionist can find and check in an eligible patient.
-   Checked-in patients appear in the correct doctor's queue.
-   Queue state remains consistent across receptionist and doctor views.
-   Duplicate check-in is prevented or safely handled.
-   Queue changes are auditable.
-   Receptionist cannot access clinical notes or prescriptions unless
    explicitly granted a permitted role.

### Dependencies

Sprints 3, 4 and 6.

------------------------------------------------------------------------

## Sprint 8 --- Doctor Workspace and Patient Context

### Objective

Provide doctors with a focused dashboard and a safe, efficient way to
open the correct patient context.

### Features and scope

**Doctor dashboard** - Today's appointments. - Upcoming appointments. -
Waiting patients. - In-consultation patients. - Completed
appointments. - Cancelled and no-show appointments. - Filters by clinic,
date and status.

**Appointment actions** - Open appointment. - Start consultation. - Mark
patient as in consultation. - Complete consultation. - Record no-show
with appropriate controls. - View appointment and queue context.

**Patient chart overview** - Patient demographics and clinic
registration. - Allergies and alerts. - Existing conditions. - Current
medications. - Previous consultations. - Previous prescriptions. -
Available lab and diagnostic reports. - Historical vitals and health
measurements.

**Multi-clinic context** - Show the clinic associated with the
appointment. - Restrict records to the doctor's authorized access. -
Support consent-based access to records from other clinics. - Display
record source and author.

### Deliverables

-   Doctor dashboard.
-   Doctor appointment workspace.
-   Patient chart overview.
-   Clinic-aware patient record access.

### Acceptance criteria

-   Doctor sees only appointments for authorized clinics.
-   Doctor can open the correct patient chart from an appointment.
-   Patient history is presented with source and date.
-   Cross-clinic records are not visible without the required
    authorization or consent.
-   Consultation start and completion states remain consistent with the
    appointment lifecycle.

### Dependencies

Sprints 3, 4, 6 and 7.

------------------------------------------------------------------------

## Sprint 9 --- Consultation and Clinical Documentation

### Objective

Implement the clinical consultation workflow and structured
documentation.

### Features and scope

**Consultation record** - Create consultation linked to appointment,
patient, doctor and clinic. - Record consultation date and time. -
Capture chief complaint and symptoms. - Capture symptom duration and
relevant history. - Record clinical examination notes. - Record
assessment and plan. - Save draft and resume later. - Finalize
consultation.

**Vitals** - Blood pressure. - Pulse. - Temperature. - Height. -
Weight. - BMI calculation from height and weight. - Respiratory rate. -
Oxygen saturation. - Measurement date, time, unit and source.

**Clinical data** - Diagnosis catalogue and search. - Support multiple
diagnoses per consultation. - Primary and secondary diagnosis. -
Clinical notes and observations. - Known allergies and adverse
reactions. - Existing medical conditions. - Current medication review.

**Clinical workflow** - Draft consultation. - In progress. -
Finalized. - Amendment or addendum workflow after finalization. - Doctor
attribution and timestamps. - Prevent unauthorized editing of finalized
records.

### Deliverables

-   Consultation workspace.
-   Vitals capture.
-   Diagnosis and clinical notes.
-   Finalization and amendment controls.

### Acceptance criteria

-   Doctor can create and save a consultation linked to the correct
    appointment.
-   Vitals retain units, timestamps and source.
-   Diagnosis and notes are attributed to the responsible doctor.
-   Finalized records cannot be silently overwritten.
-   Amendments preserve the original record and audit history.
-   Clinical data is not exposed to receptionist roles by default.

### Dependencies

Sprint 8.

------------------------------------------------------------------------

## Sprint 10 --- Prescription Management

### Objective

Enable doctors to create, approve, issue and maintain digital
prescriptions.

### Features and scope

**Medicine catalogue** - Medicine name and brand. - Generic name. -
Strength and dosage form. - Route of administration. - Catalogue
search. - Configurable active/inactive status. - Avoid implying that
catalogue presence is a clinical recommendation.

**Prescription creation** - Create prescription from consultation. - Add
multiple medicine items. - Dosage instructions. - Frequency. -
Duration. - Route. - Before/after food instructions. - Additional
instructions. - Start and end dates where applicable. - Non-medication
advice. - Follow-up recommendation.

**Prescription lifecycle** - Draft. - Reviewed. - Finalized / issued. -
Amended or superseded. - Doctor approval and signature representation. -
Preserve prescription versions and issue history.

**Prescription document** - Clinic branding and contact information. -
Doctor name, qualifications and registration details. - Patient
details. - Consultation date. - Medicine instructions. - Advice and
follow-up. - Prescription reference number. - PDF generation and secure
download.

**Patient access** - View prescriptions. - Download PDF. - View
historical prescriptions. - Receive notification when a prescription is
issued.

### Deliverables

-   Medicine catalogue.
-   Prescription editor.
-   Prescription lifecycle.
-   PDF prescription.
-   Patient prescription history.

### Acceptance criteria

-   Only authorized doctors can issue prescriptions.
-   A prescription must be linked to the correct patient, doctor, clinic
    and consultation.
-   Issued prescriptions preserve their original content and version
    history.
-   PDF content matches the finalized prescription.
-   Patients can access only their own or authorized dependent's
    prescriptions.
-   Prescription changes are auditable.

### Dependencies

Sprints 8 and 9.

------------------------------------------------------------------------

## Sprint 11 --- Laboratory and Diagnostic Management

### Objective

Support test recommendations, lab orders, report uploads and structured
results.

### Features and scope

**Test catalogue** - Laboratory test categories. - Test name and
description. - Sample type where relevant. - Configurable units and
reference ranges. - Diagnostic procedure catalogue. - Active/inactive
status.

**Lab orders** - Doctor recommends one or more tests. - Create lab order
linked to consultation. - Record ordering doctor and clinic. - Track
requested, collected, processing, completed and cancelled states. -
Record external lab or provider details where applicable.

**Report management** - Upload PDF and image reports. - Associate report
with patient and lab order. - Record report date and source. - Store
files securely. - Preview and download with authorization. - Support
manually uploaded external reports.

**Structured results** - Test name. - Result value. - Unit. - Reference
range. - Abnormal flag as supplied or validated by configured rules. -
Result date and source. - Preserve original report alongside extracted
values.

**Doctor review** - View new reports. - Mark report reviewed. - Add
clinical review note. - Link findings to follow-up consultation.

### Deliverables

-   Test catalogue.
-   Lab order workflow.
-   Secure report upload and viewing.
-   Structured result capture.
-   Doctor report review.

### Acceptance criteria

-   Doctor can order tests from a consultation.
-   Authorized users can upload and view reports.
-   Each report is linked to the correct patient and, where applicable,
    order.
-   Structured values preserve units, reference ranges and source.
-   Original uploaded files remain available.
-   Unauthorized users cannot retrieve report files by guessing
    identifiers or URLs.

### Dependencies

Sprints 8 and 9. Prescription workflow can be developed in parallel if
planning permits.

------------------------------------------------------------------------

## Sprint 12 --- Medical Records and Patient Timeline

### Objective

Create the longitudinal patient record that unifies consultations,
prescriptions, laboratory reports and other medical documents.

### Features and scope

**Medical record repository** - Consultation records. - Prescriptions. -
Lab reports and results. - Diagnostic reports. - Allergies. -
Conditions. - Surgeries and procedures. - Medication history. -
Vaccination records, if captured. - External medical documents uploaded
by patients.

**Medical timeline** - Chronological events. - Filters by record type,
clinic, doctor and date. - Event detail view. - Source clinic and
author. - Links between appointment, consultation, prescription and
report.

**Patient-uploaded documents** - Upload document. - Categorize
document. - Add date and description. - Associate with a family
profile. - Review and correct metadata.

**Record access and sharing** - Record owner and originating clinic. -
Patient consent and authorization model. - Grant, view, expire and
revoke sharing permissions. - Purpose and scope of sharing. - Access
history. - Emergency access policy only if explicitly designed, legally
reviewed and audited.

**Record integrity** - Version and amendment history. - Soft deletion or
retention handling according to policy. - Audit sensitive access and
changes. - Secure file access.

### Deliverables

-   Unified patient medical record.
-   Timeline UI and APIs.
-   Patient document upload.
-   Consent-based sharing foundation.
-   Record access audit trail.

### Acceptance criteria

-   A patient's authorized records appear in chronological order.
-   Every event identifies its source and author where applicable.
-   Patient-uploaded files are distinguishable from clinician-authored
    records.
-   Cross-clinic access requires an appropriate authorization.
-   Revoked or expired sharing no longer grants access.
-   Sensitive record access is auditable.

### Dependencies

Sprints 3, 9, 10 and 11.

------------------------------------------------------------------------

## Sprint 13 --- Patient Portal and Health Dashboard

### Objective

Deliver the complete patient-facing experience for appointments, family
profiles and medical records.

### Features and scope

**Patient home dashboard** - Upcoming appointments. - Recent
appointments. - Pending actions. - Recent prescriptions. - Recent lab
reports. - Follow-up reminders. - Quick links to family profiles.

**Doctor and clinic discovery** - Search and filter clinics. - Search
doctors by name and specialization. - View doctor profile and clinic
association. - View consultation fee and available slots. - Book
appointment.

**Appointment management** - View upcoming and past appointments. -
Cancel or reschedule according to policy. - View appointment status. -
View booking reference. - View appointment details.

**Medical records** - View medical timeline. - View and download
prescriptions. - View and download lab reports. - View consultation
summaries made available to the patient. - Upload external medical
documents. - Manage record-sharing consent.

**Health dashboard** - Historical blood pressure readings. - Blood sugar
and HbA1c trends where data exists. - Cholesterol trends where data
exists. - Weight and BMI trends. - Date-range filters. - Show units,
measurement dates and data source. - Clearly distinguish missing data
from normal results.

**Family management** - Switch between family profiles. - Book
appointments for authorized dependents. - View permitted dependent
records. - Apply appropriate guardian and consent rules.

### Deliverables

-   Complete patient dashboard.
-   Doctor discovery and booking experience.
-   Patient record views.
-   Health trend charts.
-   Family profile experience.

### Acceptance criteria

-   Patient can complete the appointment journey without staff
    assistance.
-   Patient can access their own and authorized dependent records.
-   Health charts show dated values, units and source.
-   No unsupported diagnosis or treatment recommendation is generated by
    the dashboard.
-   Responsive layouts work on common mobile and desktop screen sizes.

### Dependencies

Sprints 3, 5, 6 and 12.

------------------------------------------------------------------------

## Sprint 14 --- Billing and Payments

### Objective

Provide basic clinic billing and payment tracking for appointments and
services.

### Features and scope

**Billing configuration** - Consultation fee by doctor and clinic. -
Follow-up fee. - Configurable service charges. - Discounts and
adjustments with permissions. - Tax configuration subject to
clinic/accounting requirements.

**Invoices** - Generate invoice for appointment or service. - Invoice
number and date. - Patient and clinic details. - Line items and
totals. - Invoice status. - PDF invoice and receipt.

**Payment capture** - Cash. - UPI recorded as offline payment. - Card or
bank transfer recorded as offline payment. - Online payment gateway
integration as a separately configured capability. - Payment reference
and transaction status. - Partial payments where enabled.

**Refunds and adjustments** - Refund request and approval. - Refund
reason. - Refund status. - Payment reversal or adjustment record. -
Preserve financial audit history.

**Receptionist billing view** - Pending payments. - Paid invoices. -
Daily collection summary. - Search by patient, invoice or appointment.

### Deliverables

-   Billing and invoice module.
-   Payment recording.
-   Receipt generation.
-   Refund and adjustment workflow.
-   Basic collection reports.

### Acceptance criteria

-   Authorized staff can generate invoices and record payments.
-   Invoice totals are calculated consistently.
-   Duplicate payment submissions are safely handled.
-   Refunds and adjustments retain the original transaction history.
-   Payment status is visible to authorized clinic and patient users.
-   Online payment success is based on verified provider callbacks, not
    frontend claims.

### Dependencies

Sprints 2, 6 and 7.

------------------------------------------------------------------------

## Sprint 15 --- Notifications and Reminders

### Objective

Provide reliable communication for appointments, reminders and important
patient actions.

### Features and scope

**Notification framework** - Notification templates. - Event-based
notification triggers. - Delivery status tracking. - Retry and failure
handling. - User notification preferences. - Tenant/clinic-specific
templates and branding.

**Channels** - Email. - SMS. - WhatsApp through an approved provider and
configured templates. - In-app notifications.

**Appointment notifications** - Booking confirmation. - Rescheduling. -
Cancellation. - Upcoming appointment reminder. - Check-in and queue
updates where appropriate. - No-show follow-up, if configured.

**Clinical and patient notifications** - Prescription available. - Lab
report available. - Follow-up due. - Payment receipt. - Important clinic
announcements.

**Operational controls** - Background delivery. - Idempotency to avoid
duplicate messages. - Delivery logs. - Retry policies. - Failed
notification dashboard. - Respect communication preferences and
applicable consent requirements.

### Deliverables

-   Notification service.
-   Template management.
-   Email and at least one configured messaging channel.
-   Reminder scheduling.
-   Delivery monitoring.

### Acceptance criteria

-   Eligible events trigger the correct notification.
-   Duplicate events do not create duplicate messages.
-   Failed delivery is logged and retried according to policy.
-   Users can manage permitted communication preferences.
-   Sensitive medical details are not unnecessarily included in
    messages.
-   Notification failures do not break appointment or consultation
    transactions.

### Dependencies

Sprints 2, 6, 10, 11 and 14. The notification foundation can be
developed earlier if needed.

------------------------------------------------------------------------

## Sprint 16 --- Clinic and Health Analytics

### Objective

Provide operational insights to clinic administrators and descriptive
longitudinal health trends to doctors and patients.

### Features and scope

**Clinic operational analytics** - Total appointments by day, week and
month. - Appointments by doctor. - Appointments by specialization. - New
versus returning patients. - Cancellation rate. - No-show rate. -
Average waiting time. - Average consultation duration. - Follow-up
completion rate.

**Financial analytics** - Daily and monthly collections. - Revenue by
doctor. - Revenue by service. - Outstanding payments. - Refunds and
adjustments. - Payment method breakdown.

**Doctor analytics** - Appointment workload. - Completed
consultations. - Follow-up workload. - Consultation duration trends. -
Patient volume trends.

**Patient health analytics** - Historical vital trends. - Blood pressure
readings over time. - Blood glucose and HbA1c trends. - Lipid results
over time. - Weight and BMI trends. - Data completeness and measurement
frequency. - Configurable threshold flags for clinician review.

**Reporting** - Date filters. - Clinic and doctor filters. - Export to
CSV/PDF where appropriate. - Role-based access to reports. - Clear
metric definitions and calculation rules.

### Deliverables

-   Clinic admin analytics dashboard.
-   Doctor workload dashboard.
-   Patient health trend visualizations.
-   Exportable reports.

### Acceptance criteria

-   Metrics reconcile with underlying appointment and billing records.
-   Analytics respect tenant, clinic and role permissions.
-   Health trends show source, units and dates.
-   Missing or incomparable measurements are not misleadingly plotted as
    equivalent.
-   Threshold alerts are descriptive and configured for clinical review,
    not presented as diagnoses.

### Dependencies

Sprints 6, 9, 11, 12 and 14.

------------------------------------------------------------------------

## Sprint 17 --- AI-Assisted Workflows

### Objective

Introduce carefully scoped AI capabilities that assist clinicians and
patients without replacing clinical judgment.

### Features and scope

**AI foundation** - AI service abstraction. - Model/provider
configuration. - Prompt and workflow versioning. - Secure context
retrieval. - Logging and evaluation framework. - Data minimization and
access controls. - Human review and approval states.

**Medical history summarization** - Summarize authorized patient
records. - Highlight relevant historical consultations, medications,
allergies and test results. - Include source references and dates. -
Identify missing or conflicting information rather than guessing.

**Consultation documentation assistant** - Convert doctor-provided rough
notes into structured draft sections. - Suggest formatting and
organization. - Preserve original input. - Require doctor review before
saving as finalized clinical documentation.

**Lab report extraction** - OCR and document parsing for supported
reports. - Extract test names, values, units, reference ranges and
dates. - Link extracted values to the original report. - Mark uncertain
fields for manual verification. - Do not silently convert uncertain
extraction into confirmed clinical data.

**Patient-facing assistant** - Answer administrative questions about
appointments and available records. - Explain where a patient can find a
prescription or report. - Avoid diagnosis, medication changes and
treatment recommendations. - Escalate clinical questions to the clinic
or doctor.

**AI governance** - Consent and appropriate legal basis. - Authorized
record retrieval only. - No cross-patient data leakage. - Human approval
for clinical outputs. - Evaluation for accuracy, hallucination and
unsafe responses. - Retention and logging policies.

### Deliverables

-   AI integration layer.
-   Patient history summarization.
-   Doctor documentation assistant.
-   Lab report extraction prototype.
-   Guardrails and evaluation tests.

### Acceptance criteria

-   AI can access only records the requesting user is authorized to
    access.
-   Generated clinical content is clearly marked as a draft.
-   Doctor approval is required before clinical content is finalized.
-   Extracted report values retain links to source documents.
-   Uncertain extraction is flagged for review.
-   AI does not independently issue prescriptions or diagnoses.
-   Core application workflows remain operational if the AI provider is
    unavailable.

### Dependencies

Sprints 9, 11 and 12. The AI service foundation can be prototyped
earlier without becoming a dependency.

------------------------------------------------------------------------

## Sprint 18 --- Workflow Automation and MCP

### Objective

Automate operational workflows and expose carefully controlled
application capabilities to approved AI agents and automation tools.

### Features and scope

**n8n automation** - Appointment reminder workflows. - Follow-up
reminder workflows. - New patient registration notifications. - Lab
report availability notifications. - Daily clinic summary. - Failed
notification alerting. - Configurable clinic-level workflow activation.

**MCP integration** - Read-only appointment lookup tool. - Read-only
doctor availability lookup tool. - Patient record lookup restricted by
identity and authorization. - Appointment booking tool with validation
and confirmation. - Follow-up task creation. - Notification trigger
where permitted.

**Agent workflows** - Patient appointment assistant. - Receptionist
operational assistant. - Clinic daily summary assistant. - Doctor
patient-history retrieval assistant.

**Safety and governance** - Authenticate every tool invocation. -
Enforce the same application permissions as normal APIs. - Require
confirmation for consequential actions. - Idempotency for booking and
payment-related actions. - Tool invocation audit logs. - Rate limits and
abuse protection. - Prevent agents from bypassing consent and clinic
boundaries.

### Deliverables

-   n8n workflows.
-   MCP server and approved tools.
-   Agent workflow prototypes.
-   Tool authorization and audit controls.

### Acceptance criteria

-   Automated workflows execute only for eligible events.
-   Repeated workflow events do not create duplicate bookings or
    notifications.
-   MCP tools enforce tenant, clinic and patient permissions.
-   Consequential actions require the configured confirmation process.
-   Tool calls are auditable.
-   Automation failure does not corrupt core application data.

### Dependencies

Sprints 6, 12, 15 and 17.

------------------------------------------------------------------------

## Sprint 19 --- ABDM and Interoperability Readiness

### Objective

Prepare the platform for standards-based healthcare interoperability and
implement a carefully scoped ABDM integration subject to current program
requirements and approvals.

### Features and scope

**Interoperability foundation** - Review relevant ABDM ecosystem
specifications and onboarding requirements. - Define patient identity
mapping and ABHA-related data handling. - Define healthcare facility and
professional identity mapping where applicable. - Establish consent
lifecycle and purpose-of-use handling. - Map internal clinical data to
applicable FHIR resources. - Define terminology, code systems and data
validation strategy.

**FHIR readiness** - Patient mapping. - Practitioner and organization
mapping. - Encounter mapping. - Observation mapping for vitals and lab
results. - Diagnostic report mapping. - Medication and prescription
mapping where supported by the selected profile. - Document references
and provenance.

**ABDM integration scope** - Implement only the approved and supported
integration flows selected for the release. - Handle authentication and
consent artifacts securely. - Handle health information requests and
responses according to applicable specifications. - Validate inbound and
outbound payloads. - Maintain correlation IDs and audit records. -
Provide retry and failure handling.

**Governance** - Patient-facing consent experience. - Consent withdrawal
and expiry handling. - Access-purpose enforcement. - Data
minimization. - Operational monitoring and support procedures.

### Deliverables

-   Interoperability design.
-   FHIR mapping and validation.
-   ABDM integration prototype or approved integration flows.
-   Consent and exchange audit trail.
-   Integration test evidence.

### Acceptance criteria

-   Internal records map consistently to the selected FHIR profiles.
-   Consent is checked before permitted data exchange.
-   Expired or withdrawn consent blocks subsequent access as required.
-   Exchange requests and responses are auditable.
-   Integration failures are visible and recoverable.
-   No claim of ABDM certification or production connectivity is made
    without completing the applicable onboarding, testing and approval
    process.

### Dependencies

Sprints 2, 3, 9, 11 and 12.

------------------------------------------------------------------------

## Sprint 20 --- End-to-End Validation and Release Readiness

### Objective

Validate complete business workflows, address release-blocking issues
and prepare a release candidate.

### Features and scope

**End-to-end business scenarios** - Tenant onboarding and clinic
setup. - Add doctor and receptionist. - Configure doctor schedule and
leave. - Patient self-registration. - Family member registration. -
Patient appointment booking. - Receptionist booking and walk-in. -
Check-in and queue progression. - Doctor consultation and vitals. -
Diagnosis and prescription. - Lab order and report upload. - Patient
medical timeline. - Billing and payment. - Notifications and
reminders. - Clinic analytics. - AI-assisted workflow with doctor
approval. - Consent-based record sharing. - Approved interoperability
flows.

**Security validation** - Tenant isolation. - Role and permission
matrix. - Cross-clinic access. - Patient consent enforcement. -
Authentication and session handling. - File access authorization. -
Audit log completeness. - Rate limiting and abuse scenarios. -
Dependency and configuration review.

**Reliability and performance** - Appointment concurrency tests. -
Database transaction and rollback tests. - Background job retry tests. -
File upload and download tests. - Backup and restore validation. -
Performance tests for key APIs. - Basic load tests for expected initial
usage.

**Usability and accessibility** - Responsive testing. - Browser
compatibility. - Form validation and error handling. - Keyboard
navigation for key workflows. - User acceptance testing with
representative roles.

**Release preparation** - Environment configuration. - Database
migration and rollback plan. - Monitoring and alerting. - Error
tracking. - Backup schedule. - Operational runbooks. - User guides. -
Known-issues register. - Release notes.

### Deliverables

-   End-to-end test suite.
-   Security and access-control test evidence.
-   Performance test report.
-   User acceptance sign-off.
-   Deployment and rollback runbooks.
-   Release candidate.

### Acceptance criteria

-   Critical end-to-end workflows pass.
-   No unresolved critical security or data-integrity defects.
-   Tenant and patient record isolation tests pass.
-   Backup restoration is demonstrated.
-   Monitoring and error reporting are operational.
-   Clinic, doctor, receptionist and patient workflows receive
    acceptance sign-off.
-   Release blockers and known limitations are documented.

### Dependencies

All previous sprints. Sprints 17 and 19 may be treated as optional
release tracks if AI or ABDM readiness is not required for the first
commercial release.

------------------------------------------------------------------------

# 8. Cross-Sprint Non-Functional Requirements

These are continuous requirements, not tasks to postpone until Sprint
20.

## Security and privacy

-   Enforce tenant and clinic boundaries in backend services.
-   Apply least-privilege access.
-   Encrypt network traffic and stored sensitive data using appropriate
    platform controls.
-   Store passwords using a modern password-hashing algorithm.
-   Keep secrets outside source control.
-   Audit sensitive record access and clinical changes.
-   Use short-lived access credentials and secure refresh/session
    handling.
-   Apply file-level authorization for medical documents.
-   Define consent, retention, deletion and data-subject request
    workflows.
-   Review applicable Indian privacy, healthcare and telemedicine
    obligations before production use.

## Clinical data integrity

-   Attribute clinical records to the responsible practitioner.
-   Preserve finalized prescription and consultation history.
-   Use amendment/addendum workflows rather than silent overwrites.
-   Store units, timestamps and source for measurements.
-   Preserve original uploaded reports.
-   Distinguish patient-entered, device-entered, imported and
    clinician-entered data.

## Reliability

-   Use database transactions for booking and clinical finalization.
-   Make background jobs retryable and idempotent.
-   Keep notification and AI provider failures isolated from core
    workflows.
-   Monitor failed jobs and integration errors.
-   Maintain tested backup and restore procedures.

## Accessibility and usability

-   Responsive design for desktop, tablet and mobile.
-   Clear status labels and actionable error messages.
-   Accessible form labels and keyboard navigation.
-   Avoid relying on color alone to convey clinical or operational
    status.

------------------------------------------------------------------------

# 9. Key Business Rules to Confirm During Discovery

The following rules affect data design and workflows. Confirm them
before or during the relevant sprint rather than making assumptions in
code.

1.  Can a clinic have multiple branches, and are branches independently
    configured?
2.  Can doctors work at multiple clinics and branches with different
    fees and schedules?
3.  Can patients book without creating an account, or is registration
    mandatory?
4.  Are appointments instantly confirmed or subject to clinic approval?
5.  What are the cancellation, rescheduling and no-show policies?
6.  Can receptionists modify appointments after check-in?
7.  Which roles can view clinical notes, prescriptions and lab reports?
8.  How will patients authorize cross-clinic record sharing?
9.  What is the correction and amendment policy for finalized clinical
    records?
10. Will the clinic use its own lab, an external lab, or both?
11. Is online payment required in the first release, or is recording
    cash/UPI payments sufficient?
12. Which notification channels are required at launch?
13. Which clinical terminology and medicine catalogue sources will be
    used?
14. What is the initial expected number of clinics, doctors, patients
    and concurrent users?
15. What retention, export and deletion policies apply to each record
    category?

------------------------------------------------------------------------

# 10. Suggested Release Milestones

## Milestone 1 --- Clinic Operations MVP (After Sprint 8)

**Included** - Tenant and clinic setup. - Authentication and role-based
access. - Patient registration. - Doctor and staff management. - Doctor
scheduling. - Appointment booking. - Receptionist dashboard. - Check-in
and queue. - Doctor appointment dashboard.

**Outcome:** A clinic can onboard staff, register patients, manage
schedules and run its appointment operations.

## Milestone 2 --- Clinical Management MVP (After Sprint 12)

**Included** - Consultation records. - Vitals and diagnosis. - Digital
prescriptions. - Lab orders and reports. - Medical history. - Patient
medical timeline. - Access control and consent foundation.

**Outcome:** A doctor can complete a consultation and maintain the
patient's clinical record digitally.

## Milestone 3 --- Patient and Business Platform (After Sprint 16)

**Included** - Complete patient portal. - Family profiles. - Health
dashboard. - Billing and payments. - Notifications. - Clinic and patient
analytics.

**Outcome:** The core MediFlow product is functionally complete for
clinic operations and patient engagement.

## Milestone 4 --- Intelligent and Connected Platform (After Sprints 17--19)

**Included** - AI-assisted documentation and summarization. - Lab report
extraction. - n8n automation. - MCP tools and agent workflows. - FHIR
and scoped ABDM interoperability.

**Outcome:** The platform gains carefully governed AI and healthcare
interoperability capabilities.

## Milestone 5 --- Release Candidate (Sprint 20)

**Included** - End-to-end validation. - Security and performance
testing. - Backup and restore verification. - Operational
documentation. - User acceptance. - Release and rollback readiness.

**Outcome:** A validated release candidate suitable for the intended
deployment environment, subject to required compliance and operational
approvals.

------------------------------------------------------------------------

# 11. Recommended Implementation Rules

To keep delivery incremental and avoid building disconnected modules:

1.  Complete one sprint's agreed scope and acceptance criteria before
    moving to the next dependent sprint.
2.  Every feature should include frontend, backend, database migration,
    authorization and tests where applicable.
3.  Add automated tests for both allowed and denied access paths.
4.  Use realistic test data across multiple tenants and clinics.
5.  Keep API contracts and domain terminology consistent.
6.  Do not introduce microservices unless a measured technical or
    organizational need emerges.
7.  Do not introduce AI into a workflow until the underlying non-AI
    workflow is complete and reliable.
8.  Do not treat a successful UI action as proof that a backend
    transaction succeeded.
9.  Keep clinical and financial audit history separate from ordinary
    application logs.
10. Record scope changes and deferred items explicitly at sprint
    boundaries.

## Definition of Done for Every Sprint

A sprint is complete only when:

-   Agreed features are implemented end to end.
-   Database migrations are included and tested.
-   APIs are documented.
-   Authorization and tenant isolation are verified.
-   Validation and error states are handled.
-   Automated tests pass.
-   Relevant user workflows have been manually validated.
-   No critical defects remain in the sprint scope.
-   Documentation is updated.
-   The application remains runnable through the documented Docker
    Compose setup.

------------------------------------------------------------------------

# 12. Final Product Direction

MediFlow should be built as a **multi-tenant Clinic Management SaaS with
longitudinal patient records**, not merely an appointment booking
system.

The implementation order deliberately prioritizes:

1.  Secure platform and tenant foundation.
2.  Patient, doctor and clinic identity.
3.  Scheduling and appointment operations.
4.  Consultation and clinical records.
5.  Prescriptions and diagnostics.
6.  Patient engagement and billing.
7.  Analytics.
8.  AI and automation.
9.  Healthcare interoperability.
10. End-to-end release readiness.

This sequencing delivers usable business value early while preserving a
sound foundation for the larger healthcare platform.
