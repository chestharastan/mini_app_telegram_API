from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve .env from the backend root regardless of where uvicorn is launched from.
_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Supabase REST API
    supabase_url: str = ""
    supabase_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "supabase_key",
            "SUPABASE_SERVICE_KEY",
            "SUPABASE_API_KEY",
            "SUPABASE_KEY",
        ),
    )

    # Telegram
    bot_token: str
    admin_chat_id: int = 0
    webapp_url: str = "http://localhost:5173"

    # Supabase Storage
    supabase_bucket: str = "product-images"

    # Admin auth
    admin_username: str = "admin"
    admin_password: str = "change-me-now"
    jwt_secret: str = "dev-insecure-secret-change-me"
    jwt_expire_minutes: int = 720
    # How long a phone-bound web guest session stays valid.
    web_session_expire_days: int = 30

    # CORS
    cors_origins: str = "http://localhost:5173"

    # Run the Telegram bot (long polling) inside the API process.
    enable_bot: bool = True

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def storage_enabled(self) -> bool:
        return self.supabase_configured

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
