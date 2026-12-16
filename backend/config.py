from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "TraceLens 2.0"
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://tracelens:tracelens@127.0.0.1:55432/tracelens"
    cors_origins: str = "http://localhost:5173"
    auth_secret: str = "local-development-secret-change-before-deploy-32chars"
    access_token_minutes: int = 30

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def require_production_secret(self) -> "Settings":
        if self.app_env == "production" and (
            len(self.auth_secret) < 32 or self.auth_secret.startswith("local-development")
        ):
            raise ValueError("AUTH_SECRET must be a unique secret of at least 32 characters in production")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
