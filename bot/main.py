from __future__ import annotations

from telegram.ext import Application

from bot.config import Settings, get_settings
from bot.handlers import register_handlers


def build_application(settings: Settings) -> Application:
    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .updater(None)
        .build()
    )
    application.bot_data["settings"] = settings
    register_handlers(application)
    return application


if __name__ == "__main__":
    settings = get_settings()
    build_application(settings)
    print("Bot webhook application scaffold is ready.")
