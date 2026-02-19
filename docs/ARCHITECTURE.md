# Workout Voice Logger - V1 Architecture

## Scope (Phase 1 Lock)
- Build a single-user Telegram workout logger with a web dashboard.
- Use voice notes as primary input, then transcribe + extract structured workout data.
- Start with dashboard page only (`/dashboard/{user_id}`) for web UI.

## Confirmed Decisions
- User model: single-user only (schema remains multi-user capable via `user_id`).
- Classifier model: OpenAI `gpt-4o-mini`.
- Transcription language: English only in V1.
- Timezone: `Europe/Kyiv`.
- Deployment target: Render.
- Runtime DB: Postgres (local + production).
- Bot network mode in production: webhook.
- `delete_last` should require confirmation (implemented in later phase).
- Rest-day reflections: save when no exercises are extracted.
- Week starts on Monday.
- Dashboard security: no auth/token in V1.
- Dashboard landing route redirects to `/dashboard/{SINGLE_USER_ID}`.
- CSV export: skipped in V1.
- Docker: skipped in V1.
- Command set in V1: `/start`, `/help`, `/today`, `/week`, `/history`, `/delete_last`.

## System Components
- `bot/`
  - Telegram webhook app (`python-telegram-bot` async Application API).
  - Voice handling flow:
    1. Receive voice/audio.
    2. Download media.
    3. Transcribe via OpenAI Whisper API.
    4. Extract JSON via OpenAI.
    5. Persist workout/reflection.
    6. Reply with a summary.
- `db/`
  - Async Postgres access layer.
  - Schema initialization + query functions.
- `web/`
  - FastAPI app with Jinja templates.
  - Dashboard routes:
    - `/dashboard/{user_id}` summary + charts
    - `/journal/{user_id}` reflection timeline + filters
    - `/history/{user_id}` full workout history + filters/sorting

## Data Model (Postgres)
Tables to keep (same logical model as prompt):
- `workouts`
  - `id`, `user_id`, `created_at`, `raw_transcript`, `session_date`
- `exercises`
  - `id`, `workout_id`, `name`, `sets`, `reps`, `weight`, `weight_unit`, `duration_minutes`, `distance_km`
- `reflections`
  - `id`, `workout_id`, `overall_mood`, `energy_level`, `difficulty`, `pain_notes`, `personal_notes`

Notes:
- Strength PR metric will prioritize rep performance trends, not only max weight.
- Bodyweight exercises are first-class data.

## Deployment Shape (Render)
- One web service process running FastAPI (public HTTPS endpoint).
- Telegram bot served as webhook endpoint under FastAPI.
- Managed Postgres on Render.
- Static assets served by FastAPI app.

## Build Phases (Consult-First)
1. Phase 1 (current): architecture + scaffold.
2. Phase 2: database schema + async query layer.
3. Phase 3: bot app wiring + webhook endpoint (no extraction yet).
4. Phase 4: voice transcription integration.
5. Phase 5: extraction + persistence + confirmation messages.
6. Phase 6: remaining commands, dashboard expansion, polish, and deployment guide.

Current implementation status: Phases 1 through 5 are implemented, plus Telegram commands and web route expansion from Phase 6.

I will request explicit approval before starting each next phase.
