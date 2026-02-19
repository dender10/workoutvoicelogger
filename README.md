# Workout Voice Logger

Scaffold for a Telegram voice-based workout logger with a FastAPI dashboard.

## Current Status
- Architecture locked in `docs/ARCHITECTURE.md`.
- Project structure is created.
- Postgres schema + async CRUD/aggregation queries are implemented.
- Dashboard routes are implemented: `dashboard`, `journal`, `history`.
- Dashboard pages support filters and rich views (mood/date/exercise/sort).
- Telegram webhook wiring is implemented (FastAPI endpoint + PTB app lifecycle).
- Voice/audio messages are downloaded, transcribed with OpenAI Whisper, classified with OpenAI, and saved to Postgres.
- Confirmation messages are returned after successful logging.
- Commands are implemented: `/start`, `/help`, `/today`, `/week`, `/history`, `/delete_last` (with confirmation).

## Stack
- Python 3.12+
- `python-telegram-bot==22.6`
- FastAPI + Jinja2 + Chart.js
- Postgres (`asyncpg`)

## Quick Start
1. Create and activate a Python 3.12 virtual environment.
2. Install dependencies:
   - `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill values.
4. Ensure Postgres is running and `DATABASE_URL` points to it.
5. Run the web app:
   - `uvicorn web.app:app --reload --port 8000`
6. Open:
   - `http://localhost:8000/`
7. Telegram webhook endpoint:
   - `/telegram/webhook` (or `TELEGRAM_WEBHOOK_PATH` if changed)
   - Requires header `X-Telegram-Bot-Api-Secret-Token`

## Deploy (Render)
- Full guide: `docs/DEPLOY_RENDER.md`
- Web start command:
  - `uvicorn web.app:app --host 0.0.0.0 --port $PORT`
- Required production checks:
  - `WEB_BASE_URL` uses `https://...`
  - `DATABASE_URL` points to Render Postgres
  - `TELEGRAM_WEBHOOK_SECRET` is set to a strong secret
  - `/health` returns `{"status":"ok"}`
