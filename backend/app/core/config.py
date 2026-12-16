from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "MediFlow API"
    environment: str = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://mediflow:mediflow@localhost:5432/mediflow"
    jwt_secret: str = "dev-only-change-me-dev-only-change-me"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    one_time_token_hours: int = 48
    storage_dir: str = "./storage"
    slot_hold_minutes: int = 5
    booking_window_days: int = 60  # how far ahead a slot may be booked (clinic setting overrides)
    min_notice_minutes: int = 120  # latest a patient may book before the slot starts
    cancel_cutoff_minutes: int = 240  # latest a patient may cancel or reschedule before the slot
    max_upload_bytes: int = 5 * 1024 * 1024
    cookie_secure: bool = False
    cors_origins: list[str] = ["http://localhost:5173"]
    app_url: str = "http://localhost:5173"  # linked from emails
    smtp_host: str = ""  # empty: email is not configured
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    smtp_from: str = "no-reply@mediflow.test"
    openai_api_key: str = ""  # empty: AI assistance is unavailable
    openai_model: str = "gpt-6.2-sol"
    rate_limit_factor: int = 1  # multiplies the request limits; tests raise it
    state_dir: str = ""  # where services leave signs of life for the monitor; empty: nowhere
    alert_email: str = ""  # who the monitor writes to

    @model_validator(mode="after")
    def _require_safe_settings_outside_dev(self) -> "Settings":
        if self.environment == "development":
            return self
        problems = [
            message
            for bad, message in (
                (
                    self.jwt_secret.startswith("dev-only") or len(self.jwt_secret) < 32,
                    "JWT_SECRET must be set to a strong value",
                ),
                (":mediflow@" in self.database_url, "the database must not use the default password"),
                (not self.cookie_secure, "COOKIE_SECURE must be true"),
                (not self.app_url.startswith("https://"), "APP_URL must start with https://"),
                (not self.smtp_host, "SMTP_HOST must be set, or nobody can be invited"),
            )
            if bad
        ]
        if problems:
            raise ValueError("Outside development: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
