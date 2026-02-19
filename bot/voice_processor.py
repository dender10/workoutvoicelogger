from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from openai import AsyncOpenAI


@dataclass
class VoiceProcessingResult:
    transcript: str
    extracted: dict[str, Any]


class VoiceProcessingError(Exception):
    """Base exception for voice pipeline failures."""


class VoiceClassificationError(VoiceProcessingError):
    """Raised when extraction output cannot be parsed or validated."""


class NoWorkoutDataError(VoiceProcessingError):
    """Raised when transcript has no workout exercises or reflection."""


EXTRACTION_SYSTEM_PROMPT = """
You are a workout data extraction assistant.

Given a voice transcript from a workout session, extract:
1) exercises:
   - name (standardized, lowercase preferred)
   - sets (integer or null)
   - reps (integer or null)
   - weight (number or null)
   - weight_unit ("kg" or "lbs")
   - duration_minutes (number or null)
   - distance_km (number or null)
2) reflection:
   - overall_mood: "positive" | "neutral" | "negative" | null
   - energy_level: "high" | "medium" | "low" | null
   - difficulty: "easy" | "moderate" | "hard" | null
   - pain_notes: string or null
   - personal_notes: string or null

Rules:
- Return valid JSON only.
- Always include top-level keys "exercises" and "reflection".
- If there is no exercise data, return "exercises": [].
- If there is no reflection data, return "reflection": null.
""".strip()


def _parse_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"-?\d+(?:[.,]\d+)?", value.strip())
        if not match:
            return None
        return float(match.group(0).replace(",", "."))
    return None


def _parse_int(value: Any) -> int | None:
    parsed = _parse_number(value)
    if parsed is None:
        return None
    return int(round(parsed))


def _normalize_weight_unit(value: Any) -> str:
    if not isinstance(value, str):
        return "kg"
    normalized = value.strip().lower()
    if normalized in {"kg", "kgs", "kilogram", "kilograms"}:
        return "kg"
    if normalized in {"lb", "lbs", "pound", "pounds"}:
        return "lbs"
    return "kg"


def _normalize_enum(value: Any, allowed: set[str]) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip().lower()
    return candidate if candidate in allowed else None


def _normalize_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _normalize_exercises(raw_value: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_value, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in raw_value:
        if not isinstance(item, dict):
            continue
        name = _normalize_text(item.get("name"))
        if not name:
            continue
        normalized.append(
            {
                "name": name,
                "sets": _parse_int(item.get("sets")),
                "reps": _parse_int(item.get("reps")),
                "weight": _parse_number(item.get("weight")),
                "weight_unit": _normalize_weight_unit(item.get("weight_unit")),
                "duration_minutes": _parse_number(item.get("duration_minutes")),
                "distance_km": _parse_number(item.get("distance_km")),
            }
        )
    return normalized


def _normalize_reflection(raw_value: Any) -> dict[str, Any] | None:
    if raw_value is None:
        return None
    if not isinstance(raw_value, dict):
        return None

    normalized = {
        "overall_mood": _normalize_enum(
            raw_value.get("overall_mood"), {"positive", "neutral", "negative"}
        ),
        "energy_level": _normalize_enum(
            raw_value.get("energy_level"), {"high", "medium", "low"}
        ),
        "difficulty": _normalize_enum(
            raw_value.get("difficulty"), {"easy", "moderate", "hard"}
        ),
        "pain_notes": _normalize_text(raw_value.get("pain_notes")),
        "personal_notes": _normalize_text(raw_value.get("personal_notes")),
    }
    has_data = any(value is not None for value in normalized.values())
    return normalized if has_data else None


async def extract_workout_data_with_openai(
    transcript: str,
    openai_api_key: str,
    model: str = "gpt-4o-mini",
) -> dict[str, Any]:
    client = AsyncOpenAI(api_key=openai_api_key)
    completion = await client.chat.completions.create(
        model=model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
            {"role": "user", "content": transcript},
        ],
    )
    content = completion.choices[0].message.content
    if not content:
        raise VoiceClassificationError("Model returned empty content for extraction.")

    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as error:
        raise VoiceClassificationError("Invalid JSON from extraction model.") from error

    exercises = _normalize_exercises(parsed.get("exercises"))
    reflection = _normalize_reflection(parsed.get("reflection"))
    if not exercises and reflection is None:
        raise NoWorkoutDataError("No workout data found in transcript.")

    return {"exercises": exercises, "reflection": reflection}


async def transcribe_with_openai(
    file_path: str,
    openai_api_key: str,
    language: str = "en",
    model: str = "whisper-1",
) -> str:
    client = AsyncOpenAI(api_key=openai_api_key)
    with open(file_path, "rb") as audio_file:
        response = await client.audio.transcriptions.create(
            model=model,
            file=audio_file,
            language=language,
            response_format="json",
        )

    if isinstance(response, dict):
        return str(response.get("text", "")).strip()

    text_value = getattr(response, "text", "")
    return str(text_value).strip()


async def process_voice_message(
    file_path: str,
    openai_api_key: str,
    language: str = "en",
    transcription_model: str = "whisper-1",
    classifier_model: str = "gpt-4o-mini",
) -> VoiceProcessingResult:
    transcript = await transcribe_with_openai(
        file_path=file_path,
        openai_api_key=openai_api_key,
        language=language,
        model=transcription_model,
    )
    if not transcript:
        raise NoWorkoutDataError("No speech detected in audio.")

    extracted = await extract_workout_data_with_openai(
        transcript=transcript,
        openai_api_key=openai_api_key,
        model=classifier_model,
    )
    return VoiceProcessingResult(transcript=transcript, extracted=extracted)
