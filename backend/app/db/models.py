"""Import every model so Alembic sees the full metadata."""

from app.modules.agents.models import AgentKey, AgentProposal, FollowUpTask  # noqa: F401,E402
from app.modules.ai.models import AiClinicSetting, AiConsent, AiOutput  # noqa: F401,E402
from app.modules.analytics.models import HealthThreshold  # noqa: F401,E402
from app.modules.appointments.models import Appointment, AppointmentNote, AppointmentStatusHistory  # noqa: F401,E402
from app.modules.audit.models import AuditEvent  # noqa: F401
from app.modules.billing.models import (  # noqa: F401,E402
    BillingCounter,
    BillingService,
    Invoice,
    InvoiceLine,
    Payment,
    Refund,
)
from app.modules.consultations.models import (  # noqa: F401,E402
    ClinicalItem,
    Consultation,
    ConsultationAddendum,
    ConsultationDiagnosis,
    ConsultationRevision,
    Diagnosis,
    Vitals,
)
from app.modules.doctors.models import (  # noqa: F401,E402
    Department,
    DoctorClinic,
    DoctorDocument,
    DoctorProfile,
    DoctorSpecialization,
    Specialization,
)
from app.modules.identity.models import (  # noqa: F401
    Membership,
    OneTimeToken,
    RefreshToken,
    User,
)
from app.modules.labs.models import (  # noqa: F401,E402
    LabOrder,
    LabOrderEvent,
    LabOrderItem,
    LabTest,
    LabTestParameter,
    Report,
    ReportMetadataChange,
    ReportResult,
    ReportReview,
)
from app.modules.notifications.models import Notification, StaffNoticeSetting  # noqa: F401,E402
from app.modules.patients.models import (  # noqa: F401,E402
    ClinicPatientCounter,
    ClinicRegistration,
    OtpChallenge,
    Patient,
)
from app.modules.prescriptions.models import (  # noqa: F401,E402
    Medicine,
    Prescription,
    PrescriptionEvent,
    PrescriptionItem,
)
from app.modules.records.models import RecordConsent  # noqa: F401,E402
from app.modules.scheduling.models import (  # noqa: F401,E402
    DoctorSchedule,
    ScheduleException,
    SlotReservation,
)
from app.modules.tenants.models import Clinic, Tenant  # noqa: F401
