from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    single_user_id: int
    telegram_bot_token: str
    openai_api_key: str
    openai_transcription_model: str
    openai_classifier_model: str
    transcription_language: str
    database_url: str
    web_base_url: str
    app_timezone: str
    telegram_webhook_path: str
    telegram_webhook_secret: str


def get_settings() -> Settings:
    load_dotenv()
    settings = Settings(
        single_user_id=int(os.getenv("SINGLE_USER_ID", "0")),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_transcription_model=os.getenv("OPENAI_TRANSCRIPTION_MODEL", "whisper-1"),
        openai_classifier_model=os.getenv("OPENAI_CLASSIFIER_MODEL", "gpt-4o-mini"),
        transcription_language=os.getenv("TRANSCRIPTION_LANGUAGE", "en"),
        database_url=os.getenv("DATABASE_URL", ""),
        web_base_url=os.getenv("WEB_BASE_URL", "http://localhost:8000"),
        app_timezone=os.getenv("APP_TIMEZONE", "Europe/Kyiv"),
        telegram_webhook_path=os.getenv("TELEGRAM_WEBHOOK_PATH", "/telegram/webhook"),
        telegram_webhook_secret=os.getenv("TELEGRAM_WEBHOOK_SECRET", "change-me"),
    )

    required = {
        "TELEGRAM_BOT_TOKEN": settings.telegram_bot_token,
        "OPENAI_API_KEY": settings.openai_api_key,
        "DATABASE_URL": settings.database_url,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        missing_values = ", ".join(missing)
        raise RuntimeError(f"Missing required environment values: {missing_values}")

    return settings
