from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    agents,
    ai,
    analytics,
    appointments,
    auth,
    billing,
    catalogue,
    clinics,
    consultations,
    doctors,
    health,
    labs,
    notifications,
    patients_self,
    patients_staff,
    platform,
    prescriptions,
    records,
    scheduling,
    users,
)
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    for r in (
        health.router,
        auth.router,
        platform.router,
        clinics.router,
        users.router,
        patients_staff.router,
        patients_self.router,
        catalogue.router,
        doctors.router,
        scheduling.router,
        appointments.router,
        records.router,
        consultations.router,
        prescriptions.router,
        labs.router,
        billing.router,
        notifications.router,
        agents.router,
        ai.router,
        analytics.router,
    ):
        app.include_router(r, prefix="/api/v1")
    return app


app = create_app()
