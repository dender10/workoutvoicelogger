# Codex Prompt: Workout Voice Logger — Telegram Bot + Web Dashboard

## Project Overview

Build a full-stack application consisting of:
1. A **Telegram bot** that accepts voice messages, transcribes them, and extracts structured workout data + personal reflections
2. A **web dashboard** that visualizes workout progress, reflections, and trends over time

---

## Tech Stack (use these exact versions)

- **Language:** Python 3.12+
- **Telegram Bot:** `python-telegram-bot` v22.6 (async, uses `telegram.ext` module with `Application` builder pattern — NOT the old `Updater` pattern which was removed in v20+)
- **Voice Transcription:** Groq Whisper API (free tier, model: `whisper-large-v3-turbo`) — OpenAI-compatible endpoint at `https://api.groq.com/openai/v1/audio/transcriptions`
- **AI Classification:** OpenAI GPT API (use `gpt-4o-mini` for cheap structured extraction) — or Groq's `llama-3.3-70b-versatile` as a free alternative
- **Database:** SQLite with `aiosqlite` for async access
- **Web Dashboard:** FastAPI + Jinja2 templates + Chart.js v4 for charts
- **Deployment-ready for:** Railway or Render (free tiers)

---

## Project Structure

```
workout-voice-logger/
├── bot/
│   ├── __init__.py
│   ├── main.py              # Bot entry point, Application builder
│   ├── handlers.py           # Command & message handlers
│   ├── voice_processor.py    # Download voice → transcribe → classify
│   └── config.py             # Env vars loader
├── web/
│   ├── app.py                # FastAPI app
│   ├── templates/
│   │   ├── base.html
│   │   ├── dashboard.html    # Main dashboard with charts
│   │   ├── journal.html      # Reflections/journal view
│   │   └── history.html      # Workout history table
│   └── static/
│       └── style.css
├── db/
│   ├── __init__.py
│   ├── models.py             # DB schema setup
│   └── queries.py            # CRUD operations
├── requirements.txt
├── .env.example
└── README.md
```

---

## Database Schema (SQLite)

```sql
CREATE TABLE workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,          -- Telegram user ID
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    raw_transcript TEXT NOT NULL,       -- Full voice message text
    session_date DATE NOT NULL          -- Date of the workout
);

CREATE TABLE exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id INTEGER NOT NULL,
    name TEXT NOT NULL,                 -- e.g. "squats", "bench press"
    sets INTEGER,
    reps INTEGER,
    weight REAL,                        -- in kg
    weight_unit TEXT DEFAULT 'kg',
    duration_minutes REAL,              -- for cardio
    distance_km REAL,                   -- for running/cycling
    FOREIGN KEY (workout_id) REFERENCES workouts(id)
);

CREATE TABLE reflections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id INTEGER NOT NULL,
    overall_mood TEXT,                  -- e.g. "positive", "neutral", "negative"
    energy_level TEXT,                  -- e.g. "high", "medium", "low"
    difficulty TEXT,                    -- e.g. "easy", "moderate", "hard"
    pain_notes TEXT,                    -- e.g. "right shoulder pain on bench press"
    personal_notes TEXT,               -- free-form reflection text
    FOREIGN KEY (workout_id) REFERENCES workouts(id)
);
```

---

## Core Feature: Voice Message Processing Pipeline

### Step 1: Receive voice message in Telegram
- Use `MessageHandler` with `filters.VOICE | filters.AUDIO`
- Download the voice file using `await message.voice.get_file()` then `await file.download_to_drive()`
- Telegram voice messages are in `.oga` (Ogg Opus) format
- Convert to `.wav` or `.mp3` using `pydub` or `ffmpeg` subprocess before sending to Whisper (Groq accepts: mp3, mp4, wav, m4a, ogg, webm)
  - Actually, Groq accepts `.ogg` so you can skip conversion — just send the downloaded file directly

### Step 2: Transcribe with Groq Whisper API
```python
import httpx

async def transcribe_voice(file_path: str, groq_api_key: str) -> str:
    async with httpx.AsyncClient() as client:
        with open(file_path, "rb") as f:
            response = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {groq_api_key}"},
                files={"file": (file_path, f, "audio/ogg")},
                data={
                    "model": "whisper-large-v3-turbo",
                    "response_format": "json",
                    "language": "en"  # change to "uk" for Ukrainian
                },
                timeout=30.0
            )
    return response.json()["text"]
```

### Step 3: Classify with LLM (structured extraction)
Send the transcript to GPT-4o-mini (or Groq Llama) with this system prompt:

```
You are a workout data extraction assistant. Given a voice transcript from a gym session, extract:

1. EXERCISES: For each exercise mentioned, extract:
   - name (standardized, e.g. "bench press" not "benching")
   - sets (integer or null)
   - reps (integer or null)
   - weight (number or null)
   - weight_unit ("kg" or "lbs")
   - duration_minutes (for cardio, or null)
   - distance_km (for running/cycling, or null)

2. REFLECTION: Extract the user's subjective experience:
   - overall_mood: "positive" | "neutral" | "negative"
   - energy_level: "high" | "medium" | "low"
   - difficulty: "easy" | "moderate" | "hard"
   - pain_notes: any mentions of pain, discomfort, or injury (string or null)
   - personal_notes: any other thoughts, plans, or reflections (string or null)

Respond ONLY with valid JSON, no markdown, no explanation:
{
  "exercises": [...],
  "reflection": {...}
}
```

### Step 4: Save to database and confirm to user
- Parse the JSON response
- Insert into `workouts`, `exercises`, and `reflections` tables
- Send a confirmation message back to the user summarizing what was logged:
  ```
  ✅ Workout logged!

  🏋️ Exercises:
  • Squats: 4×12 @ 80kg
  • Bench Press: 3×10 @ 60kg

  💭 Reflection:
  Mood: Positive | Energy: High | Difficulty: Easy
  ⚠️ Right shoulder pain on bench press
  📝 Consider deloading next week
  ```

---

## Telegram Bot Commands

- `/start` — Welcome message + instructions
- `/today` — Show today's logged workouts
- `/week` — Summary of this week's workouts
- `/history` — Link to the web dashboard
- `/delete_last` — Delete the most recent workout entry
- `/help` — List available commands

---

## Web Dashboard Features

### Dashboard Page (`/dashboard/{user_id}`)
- **Volume over time** — Line chart showing total volume (sets × reps × weight) per session over last 30 days
- **Exercise breakdown** — Bar chart showing most frequently performed exercises
- **PR tracker** — Table showing personal records per exercise (highest weight)
- **Streak counter** — How many consecutive days/weeks the user has logged workouts

### Journal Page (`/journal/{user_id}`)
- Chronological list of reflections with:
  - Date
  - Mood/energy/difficulty badges (color-coded)
  - Pain notes highlighted in red
  - Personal notes
- Filter by mood, date range

### History Page (`/history/{user_id}`)
- Full table of all logged workouts with exercises
- Sortable by date, exercise name
- Expandable rows to show reflection

### Charts (use Chart.js v4 via CDN)
```html
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
```

---

## Environment Variables (.env.example)

```
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
GROQ_API_KEY=your_groq_api_key
OPENAI_API_KEY=your_openai_api_key  # optional, only if using GPT for classification
DATABASE_PATH=./data/workouts.db
WEB_BASE_URL=http://localhost:8000
```

---

## Important Implementation Notes

1. **python-telegram-bot v22.6 uses async/await everywhere.** Do NOT use the old `Updater` class — it was removed. Use `Application.builder().token(TOKEN).build()` pattern.

2. **Groq's free tier** has rate limits (~30 requests/minute for Whisper). For a personal bot this is more than enough.

3. **Don't over-engineer auth for the dashboard.** Since this is a personal project, just use the Telegram user_id in the URL. If you want basic security later, add a simple token query parameter.

4. **Handle edge cases in voice processing:**
   - User sends a voice message that has no workout data (just chatting) → respond with "I couldn't find any workout data in your message. Try describing your exercises!"
   - LLM returns malformed JSON → catch the error, ask user to try again
   - Empty exercises array but valid reflection → still save it as a "rest day reflection"

5. **Support both English and Ukrainian** in transcription — set `language` parameter in Whisper API call based on user preference (can add a `/language` command to toggle).

---

## Build Order (suggested)

Start with these steps in order. Get each working before moving to the next:

1. **Basic bot** — responds to `/start`, echoes text messages
2. **Voice download** — bot receives voice, saves file locally
3. **Transcription** — integrate Groq Whisper, bot replies with transcript
4. **Classification** — add LLM extraction, bot replies with structured data
5. **Database** — save workouts to SQLite
6. **Confirmation messages** — pretty formatted replies
7. **Web dashboard** — basic FastAPI with one chart
8. **Full dashboard** — all pages, charts, and filters
9. **Polish** — error handling, edge cases, Ukrainian support
