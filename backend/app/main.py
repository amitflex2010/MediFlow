from fastapi import FastAPI, Request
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

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # answers carry health data
}


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    dev = settings.environment == "development"
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs" if dev else None,
        redoc_url=None,
        openapi_url="/openapi.json" if dev else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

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
