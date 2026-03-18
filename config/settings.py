"""Pydantic Settings from .env"""
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Bot
    BOT_TOKEN: str = Field(..., description="Telegram Bot API token")
    SUPERADMIN_TG_ID: int = Field(..., description="Telegram user_id суперадмина")
    WEBHOOK_URL: str | None = Field(None, description="Webhook URL (production)")
    WEBHOOK_PATH: str = Field("/bot", description="Webhook path")

    # Database (PostgreSQL или SQLite async URL)
    DATABASE_URL: str = Field(
        "sqlite+aiosqlite:///timetrack.db",
        description="PostgreSQL: postgresql+asyncpg://... или SQLite: sqlite+aiosqlite:///timetrack.db",
    )

    # Redis (FSM). Пусто — FSM в памяти (MemoryStorage), состояние сбрасывается при перезапуске
    REDIS_URL: str | None = Field(None, description="Redis URL или пусто для запуска без Redis")

    # Support
    SUPPORT_USERNAME: str = Field("@support_contact", description="Контакты поддержки")
    SUPPORT_EMAIL: str = Field("support@example.com", description="Email поддержки")

    # Timezone
    DEFAULT_TIMEZONE: str = Field("Europe/Moscow", description="Часовой пояс по умолчанию")

    @property
    def is_webhook(self) -> bool:
        return bool(self.WEBHOOK_URL)


def get_settings() -> Settings:
    return Settings()
