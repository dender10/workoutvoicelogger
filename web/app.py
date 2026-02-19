from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
import json
import logging
import os
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from dotenv import load_dotenv
from telegram import Update

from bot.config import Settings, get_settings
from bot.main import build_application
from db.connection import create_pool
from db.models import init_schema
from db.queries import get_dashboard_stats, get_history_rows, get_journal_entries

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
load_dotenv()
logger = logging.getLogger("workout_logger")


def _normalize_path(path: str) -> str:
    return path if path.startswith("/") else f"/{path}"


TELEGRAM_WEBHOOK_PATH = _normalize_path(
    os.getenv("TELEGRAM_WEBHOOK_PATH", "/telegram/webhook")
)


def _build_webhook_url(settings: Settings) -> str | None:
    # Telegram requires HTTPS webhook URLs.
    base_url = settings.web_base_url.rstrip("/")
    if not base_url.startswith("https://"):
        return None
    path = _normalize_path(settings.telegram_webhook_path)
    return f"{base_url}{path}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("Starting application initialization.")
    pool = await create_pool(settings.database_url)
    await init_schema(pool)
    logger.info("Database pool created and schema initialized.")
    telegram_app = build_application(settings)
    telegram_app.bot_data["db_pool"] = pool

    await telegram_app.initialize()
    await telegram_app.start()
    logger.info("Telegram application initialized and started.")

    webhook_url = _build_webhook_url(settings)
    if webhook_url:
        await telegram_app.bot.set_webhook(
            url=webhook_url,
            secret_token=settings.telegram_webhook_secret,
            allowed_updates=Update.ALL_TYPES,
        )
        logger.info("Telegram webhook registered at %s", webhook_url)
    else:
        logger.warning(
            "Webhook registration skipped because WEB_BASE_URL is not HTTPS: %s",
            settings.web_base_url,
        )

    app.state.settings = settings
    app.state.db_pool = pool
    app.state.telegram_app = telegram_app

    try:
        yield
    finally:
        logger.info("Shutting down application.")
        await telegram_app.stop()
        await telegram_app.shutdown()
        await pool.close()
        logger.info("Application shutdown complete.")


app = FastAPI(title="Workout Voice Logger", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/")
async def home(request: Request) -> RedirectResponse:
    single_user_id = request.app.state.settings.single_user_id
    return RedirectResponse(url=f"/dashboard/{single_user_id}")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(TELEGRAM_WEBHOOK_PATH)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> dict[str, bool]:
    settings = request.app.state.settings
    expected_secret = settings.telegram_webhook_secret
    if expected_secret and x_telegram_bot_api_secret_token != expected_secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook secret token",
        )

    payload = await request.json()
    update = Update.de_json(payload, request.app.state.telegram_app.bot)
    await request.app.state.telegram_app.update_queue.put(update)
    return {"ok": True}


@app.get("/dashboard/{user_id}")
async def dashboard(request: Request, user_id: int):
    timezone_name = request.app.state.settings.app_timezone
    stats = await get_dashboard_stats(
        pool=request.app.state.db_pool,
        user_id=user_id,
        timezone_name=timezone_name,
    )
    chart_payload = {
        "labels": [point["date"] for point in stats["volume_points"]],
        "values": [point["volume"] for point in stats["volume_points"]],
    }
    context = {
        "request": request,
        "user_id": user_id,
        "active_page": "dashboard",
        "summary": {
            "total_workouts": stats["total_workouts"],
            "total_exercises": stats["total_exercises"],
            "current_streak_days": stats["current_streak_days"],
        },
        "exercise_counts": stats["exercise_counts"],
        "rep_prs": stats["rep_prs"],
        "chart_payload_json": json.dumps(chart_payload),
    }
    return templates.TemplateResponse("dashboard.html", context)


@app.get("/journal/{user_id}")
async def journal(
    request: Request,
    user_id: int,
    mood: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    allowed_moods = {"positive", "neutral", "negative"}
    normalized_mood = mood.strip().lower() if isinstance(mood, str) else None
    if normalized_mood not in allowed_moods:
        normalized_mood = None

    entries = await get_journal_entries(
        pool=request.app.state.db_pool,
        user_id=user_id,
        mood=normalized_mood,
        start_date=start_date,
        end_date=end_date,
    )
    context = {
        "request": request,
        "user_id": user_id,
        "active_page": "journal",
        "entries": entries,
        "filters": {
            "mood": normalized_mood or "",
            "start_date": start_date.isoformat() if start_date else "",
            "end_date": end_date.isoformat() if end_date else "",
        },
    }
    return templates.TemplateResponse("journal.html", context)


@app.get("/history/{user_id}")
async def history(
    request: Request,
    user_id: int,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    exercise: str | None = Query(default=None),
    sort: str = Query(default="date_desc"),
):
    rows = await get_history_rows(
        pool=request.app.state.db_pool,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        exercise_query=exercise,
        sort=sort,
    )
    context = {
        "request": request,
        "user_id": user_id,
        "active_page": "history",
        "rows": rows,
        "filters": {
            "start_date": start_date.isoformat() if start_date else "",
            "end_date": end_date.isoformat() if end_date else "",
            "exercise": exercise or "",
            "sort": sort,
        },
    }
    return templates.TemplateResponse("history.html", context)
