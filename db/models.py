from __future__ import annotations

import asyncpg

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workouts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    raw_transcript TEXT NOT NULL,
    session_date DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS exercises (
    id BIGSERIAL PRIMARY KEY,
    workout_id BIGINT NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    sets INTEGER,
    reps INTEGER,
    weight DOUBLE PRECISION,
    weight_unit TEXT DEFAULT 'kg',
    duration_minutes DOUBLE PRECISION,
    distance_km DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS reflections (
    id BIGSERIAL PRIMARY KEY,
    workout_id BIGINT NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    overall_mood TEXT,
    energy_level TEXT,
    difficulty TEXT,
    pain_notes TEXT,
    personal_notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_workouts_user_session_date
    ON workouts(user_id, session_date DESC);

CREATE INDEX IF NOT EXISTS idx_exercises_workout_id
    ON exercises(workout_id);
"""


async def init_schema(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute(SCHEMA_SQL)
