from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from bot.config import Settings
from bot.voice_processor import (
    NoWorkoutDataError,
    VoiceClassificationError,
    process_voice_message,
)
from db.queries import (
    ExerciseInput,
    ReflectionInput,
    create_workout_entry,
    delete_workout_by_id,
    get_last_workout_brief,
    get_week_summary,
    get_workouts_for_date,
)


def _is_allowed_user(settings: Settings, user_id: int | None) -> bool:
    if settings.single_user_id <= 0:
        return True
    if user_id is None:
        return False
    return user_id == settings.single_user_id


def _get_target_user_id(settings: Settings, user_id: int | None) -> int | None:
    if settings.single_user_id > 0:
        return settings.single_user_id
    return user_id


def _parse_json_like(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _to_exercise_inputs(exercises: list[dict]) -> list[ExerciseInput]:
    normalized: list[ExerciseInput] = []
    for item in exercises:
        normalized.append(
            ExerciseInput(
                name=item["name"],
                sets=item.get("sets"),
                reps=item.get("reps"),
                weight=item.get("weight"),
                weight_unit=item.get("weight_unit", "kg"),
                duration_minutes=item.get("duration_minutes"),
                distance_km=item.get("distance_km"),
            )
        )
    return normalized


def _to_reflection_input(reflection: dict | None) -> ReflectionInput | None:
    if reflection is None:
        return None
    return ReflectionInput(
        overall_mood=reflection.get("overall_mood"),
        energy_level=reflection.get("energy_level"),
        difficulty=reflection.get("difficulty"),
        pain_notes=reflection.get("pain_notes"),
        personal_notes=reflection.get("personal_notes"),
    )


def _coerce_exercise_inputs(raw_value: Any) -> list[ExerciseInput]:
    parsed = _parse_json_like(raw_value)
    if not isinstance(parsed, list):
        return []
    safe_items = [item for item in parsed if isinstance(item, dict)]
    return _to_exercise_inputs(safe_items)


def _coerce_reflection_input(raw_value: Any) -> ReflectionInput | None:
    parsed = _parse_json_like(raw_value)
    if not isinstance(parsed, dict):
        return None
    return _to_reflection_input(parsed)


def _exercise_line(exercise: ExerciseInput) -> str:
    fragments: list[str] = []
    if exercise.sets is not None and exercise.reps is not None:
        fragments.append(f"{exercise.sets}x{exercise.reps}")
    elif exercise.reps is not None:
        fragments.append(f"{exercise.reps} reps")
    elif exercise.sets is not None:
        fragments.append(f"{exercise.sets} sets")

    if exercise.weight is not None:
        fragments.append(f"@ {exercise.weight:g}{exercise.weight_unit}")
    if exercise.duration_minutes is not None:
        fragments.append(f"{exercise.duration_minutes:g} min")
    if exercise.distance_km is not None:
        fragments.append(f"{exercise.distance_km:g} km")

    details = ", ".join(fragments)
    name = exercise.name.title()
    return f"- {name}: {details}" if details else f"- {name}"


def _build_confirmation_message(
    exercises: list[ExerciseInput], reflection: ReflectionInput | None
) -> str:
    lines = ["Workout logged.", "", "Exercises:"]
    if exercises:
        lines.extend(_exercise_line(exercise) for exercise in exercises)
    else:
        lines.append("- Rest day reflection (no exercises detected)")

    lines.extend(["", "Reflection:"])
    if reflection is None:
        lines.append("No reflection details.")
        return "\n".join(lines)

    mood = reflection.overall_mood or "n/a"
    energy = reflection.energy_level or "n/a"
    difficulty = reflection.difficulty or "n/a"
    lines.append(
        f"Mood: {mood.title()} | Energy: {energy.title()} | Difficulty: {difficulty.title()}"
    )
    if reflection.pain_notes:
        lines.append(f"Pain: {reflection.pain_notes}")
    if reflection.personal_notes:
        lines.append(f"Notes: {reflection.personal_notes}")
    return "\n".join(lines)


def _format_today_message(workouts: list[dict], today: date) -> str:
    lines = [f"Today ({today.isoformat()}): {len(workouts)} workout(s)"]
    for index, workout in enumerate(workouts, start=1):
        created_at = workout.get("created_at")
        time_label = (
            created_at.strftime("%H:%M")
            if isinstance(created_at, datetime)
            else "unknown time"
        )
        lines.extend(["", f"Session {index} ({time_label})"])

        exercises = _coerce_exercise_inputs(workout.get("exercises"))
        if exercises:
            lines.extend(_exercise_line(exercise) for exercise in exercises)
        else:
            lines.append("- Rest day reflection (no exercises)")

        reflection = _coerce_reflection_input(workout.get("reflection"))
        if reflection:
            mood = reflection.overall_mood or "n/a"
            energy = reflection.energy_level or "n/a"
            difficulty = reflection.difficulty or "n/a"
            lines.append(
                f"Reflection: {mood.title()} | {energy.title()} | {difficulty.title()}"
            )

    return "\n".join(lines)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return
    settings: Settings = context.application.bot_data["settings"]
    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    await message.reply_text(
        "Welcome to Workout Voice Logger.\n"
        "Send a voice note describing your workout and I will log it.\n\n"
        "Use /help to see available commands."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return
    settings: Settings = context.application.bot_data["settings"]
    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    await message.reply_text(
        "Available commands:\n"
        "/start - Start bot and show usage\n"
        "/help - Show this help\n"
        "/today - Show today's workouts\n"
        "/week - Show current week summary\n"
        "/history - Open workout history page\n"
        "/delete_last - Delete latest workout (with confirmation)"
    )


async def today_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return

    settings: Settings = context.application.bot_data["settings"]
    db_pool = context.application.bot_data.get("db_pool")
    if db_pool is None:
        await message.reply_text("Database connection is not available yet. Try again shortly.")
        return

    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    target_user_id = _get_target_user_id(settings, user_id)
    if target_user_id is None:
        await message.reply_text("Unable to resolve user profile.")
        return

    today = datetime.now(ZoneInfo(settings.app_timezone)).date()
    workouts = await get_workouts_for_date(db_pool, target_user_id, today)
    if not workouts:
        await message.reply_text(f"No workouts logged for today ({today.isoformat()}).")
        return

    await message.reply_text(_format_today_message(workouts, today))


async def week_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return

    settings: Settings = context.application.bot_data["settings"]
    db_pool = context.application.bot_data.get("db_pool")
    if db_pool is None:
        await message.reply_text("Database connection is not available yet. Try again shortly.")
        return

    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    target_user_id = _get_target_user_id(settings, user_id)
    if target_user_id is None:
        await message.reply_text("Unable to resolve user profile.")
        return

    today = datetime.now(ZoneInfo(settings.app_timezone)).date()
    week_start = today - timedelta(days=today.weekday())
    summary = await get_week_summary(
        db_pool, target_user_id, week_start=week_start, week_end=today
    )
    if summary["workouts_count"] == 0:
        await message.reply_text(
            f"No workouts logged this week ({week_start.isoformat()} to {today.isoformat()})."
        )
        return

    lines = [
        f"Week summary ({week_start.isoformat()} to {today.isoformat()}):",
        f"Workouts: {summary['workouts_count']}",
        f"Exercise entries: {summary['exercises_count']}",
        f"Total reps: {summary['total_reps']}",
        f"Total volume: {summary['total_volume']:.1f}",
    ]
    top_exercises = summary["top_exercises"]
    if top_exercises:
        lines.append("Top exercises:")
        lines.extend(f"- {row['name']}: {row['count']}" for row in top_exercises)

    await message.reply_text("\n".join(lines))


async def history_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return

    settings: Settings = context.application.bot_data["settings"]
    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    target_user_id = _get_target_user_id(settings, user_id)
    if target_user_id is None:
        await message.reply_text("Unable to resolve user profile.")
        return

    base_url = settings.web_base_url.rstrip("/")
    await message.reply_text(f"History: {base_url}/history/{target_user_id}")


async def delete_last_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message:
        return

    settings: Settings = context.application.bot_data["settings"]
    db_pool = context.application.bot_data.get("db_pool")
    if db_pool is None:
        await message.reply_text("Database connection is not available yet. Try again shortly.")
        return

    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    target_user_id = _get_target_user_id(settings, user_id)
    if target_user_id is None:
        await message.reply_text("Unable to resolve user profile.")
        return

    workout = await get_last_workout_brief(db_pool, target_user_id)
    if workout is None:
        await message.reply_text("No workouts to delete.")
        return

    workout_id = int(workout["workout_id"])
    date_label = workout["session_date"].isoformat()
    exercise_count = int(workout["exercise_count"])
    exercise_names = workout["exercise_names"] or "No exercises"

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Delete", callback_data=f"delc:{workout_id}"),
                InlineKeyboardButton("Cancel", callback_data="dela"),
            ]
        ]
    )
    await message.reply_text(
        "Confirm deletion of latest workout?\n"
        f"Date: {date_label}\n"
        f"Exercises: {exercise_count}\n"
        f"Names: {exercise_names}",
        reply_markup=keyboard,
    )


async def handle_delete_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()

    settings: Settings = context.application.bot_data["settings"]
    db_pool = context.application.bot_data.get("db_pool")
    if db_pool is None:
        await query.edit_message_text("Database connection is not available yet.")
        return

    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await query.edit_message_text("This bot is configured for a different Telegram user.")
        return

    target_user_id = _get_target_user_id(settings, user_id)
    if target_user_id is None:
        await query.edit_message_text("Unable to resolve user profile.")
        return

    data = query.data or ""
    if data == "dela":
        await query.edit_message_text("Delete cancelled.")
        return
    if not data.startswith("delc:"):
        await query.edit_message_text("Unknown action.")
        return

    try:
        workout_id = int(data.split(":", maxsplit=1)[1])
    except (IndexError, ValueError):
        await query.edit_message_text("Invalid delete request.")
        return

    deleted = await delete_workout_by_id(db_pool, target_user_id, workout_id)
    if deleted:
        await query.edit_message_text(f"Deleted workout #{workout_id}.")
    else:
        await query.edit_message_text(
            "Workout was already removed or changed. Run /delete_last again."
        )


async def handle_text_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    del context
    if update.effective_message:
        await update.effective_message.reply_text(
            "Bot is connected. Send a voice note and I will log your workout."
        )


async def handle_voice_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    message = update.effective_message
    if not message:
        return

    settings: Settings = context.application.bot_data["settings"]
    db_pool = context.application.bot_data.get("db_pool")
    if db_pool is None:
        await message.reply_text("Database connection is not available yet. Try again shortly.")
        return

    user_id = update.effective_user.id if update.effective_user else None
    if not _is_allowed_user(settings, user_id):
        await message.reply_text("This bot is configured for a different Telegram user.")
        return

    media = message.voice or message.audio
    if media is None:
        await message.reply_text("Unsupported media type. Please send a voice note or audio file.")
        return

    await message.reply_text("Transcribing your audio...")

    file_suffix = ".ogg"
    if message.audio and message.audio.file_name:
        detected_suffix = Path(message.audio.file_name).suffix
        if detected_suffix:
            file_suffix = detected_suffix

    temp_path: str | None = None
    try:
        telegram_file = await media.get_file()
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_suffix) as temp_file:
            temp_path = temp_file.name
        await telegram_file.download_to_drive(custom_path=temp_path)

        result = await process_voice_message(
            file_path=temp_path,
            openai_api_key=settings.openai_api_key,
            language=settings.transcription_language,
            transcription_model=settings.openai_transcription_model,
            classifier_model=settings.openai_classifier_model,
        )

        exercises = _to_exercise_inputs(result.extracted["exercises"])
        reflection = _to_reflection_input(result.extracted.get("reflection"))
        session_date = datetime.now(ZoneInfo(settings.app_timezone)).date()

        await create_workout_entry(
            pool=db_pool,
            user_id=user_id or settings.single_user_id,
            raw_transcript=result.transcript,
            session_date=session_date,
            exercises=exercises,
            reflection=reflection,
        )

        await message.reply_text(_build_confirmation_message(exercises, reflection))
    except NoWorkoutDataError:
        await message.reply_text(
            "I couldn't find any workout data in your message. "
            "Try describing your exercises."
        )
    except VoiceClassificationError:
        await message.reply_text(
            "I couldn't parse workout details from the transcript. Please try again."
        )
    except Exception:
        await message.reply_text(
            "Voice processing failed. Please try again in a moment."
        )
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def register_handlers(application: Application) -> None:
    application.add_handler(
        CallbackQueryHandler(handle_delete_callback, pattern=r"^del(a|c:\d+)$")
    )
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("today", today_command))
    application.add_handler(CommandHandler("week", week_command))
    application.add_handler(CommandHandler("history", history_command))
    application.add_handler(CommandHandler("delete_last", delete_last_command))
    application.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice_message))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
    )
