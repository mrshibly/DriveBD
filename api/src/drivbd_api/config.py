"""Application configuration using pydantic-settings."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the DrivBD API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database (optional: falls back to InMemoryStore when unset)
    database_url: str | None = None

    # Cloudflare R2 / S3-compatible storage (optional: falls back to local_storage_dir)
    r2_endpoint: str | None = None
    r2_bucket: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    local_storage_dir: str = "./local_storage"

    # Email notifications via Resend (optional: logs safely when unset)
    resend_api_key: str | None = None
    email_from: str = "DrivBD <noreply@drivbd.com>"

    # Authentication
    jwt_secret: str = "dev-insecure-jwt-secret-change-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24 * 7
    magic_token_expire_minutes: int = 15
    google_client_id: str | None = None

    # App & CORS
    frontend_url: str = "http://localhost:3000"
    environment: str = "development"

    # Quotas & retention
    max_builds_per_day: int = 2
    map_retention_days: int = 30

    @property
    def is_r2_configured(self) -> bool:
        return all(
            [
                self.r2_endpoint,
                self.r2_bucket,
                self.r2_access_key_id,
                self.r2_secret_access_key,
            ]
        )

    @property
    def local_storage_path(self) -> Path:
        return Path(self.local_storage_dir)


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
