from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, clinics, health, platform, users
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
    for r in (health.router, auth.router, platform.router, clinics.router, users.router):
        app.include_router(r, prefix="/api/v1")
    return app


app = create_app()
