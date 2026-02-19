from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import asyncpg


@dataclass(frozen=True)
class ExerciseInput:
    name: str
    sets: int | None = None
    reps: int | None = None
    weight: float | None = None
    weight_unit: str = "kg"
    duration_minutes: float | None = None
    distance_km: float | None = None


@dataclass(frozen=True)
class ReflectionInput:
    overall_mood: str | None = None
    energy_level: str | None = None
    difficulty: str | None = None
    pain_notes: str | None = None
    personal_notes: str | None = None


def _decode_json_if_needed(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


async def create_workout_entry(
    pool: asyncpg.Pool,
    user_id: int,
    raw_transcript: str,
    session_date: date,
    exercises: list[ExerciseInput],
    reflection: ReflectionInput | None,
) -> int:
    insert_workout_sql = """
        INSERT INTO workouts (user_id, raw_transcript, session_date)
        VALUES ($1, $2, $3)
        RETURNING id
    """
    insert_exercise_sql = """
        INSERT INTO exercises (
            workout_id, name, sets, reps, weight, weight_unit, duration_minutes, distance_km
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
    """
    insert_reflection_sql = """
        INSERT INTO reflections (
            workout_id, overall_mood, energy_level, difficulty, pain_notes, personal_notes
        )
        VALUES ($1, $2, $3, $4, $5, $6)
    """

    async with pool.acquire() as conn:
        async with conn.transaction():
            workout_id = await conn.fetchval(
                insert_workout_sql, user_id, raw_transcript, session_date
            )

            if exercises:
                exercise_rows = [
                    (
                        workout_id,
                        exercise.name,
                        exercise.sets,
                        exercise.reps,
                        exercise.weight,
                        exercise.weight_unit,
                        exercise.duration_minutes,
                        exercise.distance_km,
                    )
                    for exercise in exercises
                ]
                await conn.executemany(insert_exercise_sql, exercise_rows)

            if reflection is not None:
                await conn.execute(
                    insert_reflection_sql,
                    workout_id,
                    reflection.overall_mood,
                    reflection.energy_level,
                    reflection.difficulty,
                    reflection.pain_notes,
                    reflection.personal_notes,
                )

    return int(workout_id)


async def delete_last_workout(pool: asyncpg.Pool, user_id: int) -> int | None:
    delete_sql = """
        DELETE FROM workouts
        WHERE id = (
            SELECT id
            FROM workouts
            WHERE user_id = $1
            ORDER BY session_date DESC, created_at DESC, id DESC
            LIMIT 1
        )
        RETURNING id
    """
    async with pool.acquire() as conn:
        deleted_id = await conn.fetchval(delete_sql, user_id)
    return int(deleted_id) if deleted_id is not None else None


async def delete_workout_by_id(
    pool: asyncpg.Pool, user_id: int, workout_id: int
) -> bool:
    delete_sql = """
        DELETE FROM workouts
        WHERE id = $1 AND user_id = $2
        RETURNING id
    """
    async with pool.acquire() as conn:
        deleted_id = await conn.fetchval(delete_sql, workout_id, user_id)
    return deleted_id is not None


async def get_last_workout_brief(pool: asyncpg.Pool, user_id: int) -> dict | None:
    query = """
        SELECT
            w.id AS workout_id,
            w.session_date,
            w.created_at,
            COUNT(e.id)::INT AS exercise_count,
            COALESCE(
                string_agg(
                    DISTINCT INITCAP(LOWER(TRIM(e.name))),
                    ', ' ORDER BY INITCAP(LOWER(TRIM(e.name)))
                ),
                ''
            ) AS exercise_names
        FROM workouts w
        LEFT JOIN exercises e ON e.workout_id = w.id
        WHERE w.user_id = $1
        GROUP BY w.id
        ORDER BY w.session_date DESC, w.created_at DESC, w.id DESC
        LIMIT 1
    """
    async with pool.acquire() as conn:
        row = await conn.fetchrow(query, user_id)
    return dict(row) if row else None


async def get_workouts_for_date(
    pool: asyncpg.Pool, user_id: int, session_date: date
) -> list[dict]:
    query = """
        SELECT
            w.id AS workout_id,
            w.session_date,
            w.created_at,
            w.raw_transcript,
            COALESCE(
                json_agg(
                    json_build_object(
                        'name', e.name,
                        'sets', e.sets,
                        'reps', e.reps,
                        'weight', e.weight,
                        'weight_unit', e.weight_unit,
                        'duration_minutes', e.duration_minutes,
                        'distance_km', e.distance_km
                    )
                ) FILTER (WHERE e.id IS NOT NULL),
                '[]'::json
            ) AS exercises,
            (
                SELECT row_to_json(r)
                FROM (
                    SELECT
                        overall_mood,
                        energy_level,
                        difficulty,
                        pain_notes,
                        personal_notes
                    FROM reflections
                    WHERE workout_id = w.id
                    LIMIT 1
                ) AS r
            ) AS reflection
        FROM workouts w
        LEFT JOIN exercises e ON e.workout_id = w.id
        WHERE w.user_id = $1 AND w.session_date = $2
        GROUP BY w.id
        ORDER BY w.created_at DESC
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(query, user_id, session_date)

    normalized_rows: list[dict] = []
    for row in rows:
        item = dict(row)
        item["exercises"] = _decode_json_if_needed(item.get("exercises"))
        item["reflection"] = _decode_json_if_needed(item.get("reflection"))
        normalized_rows.append(item)
    return normalized_rows


async def get_week_summary(
    pool: asyncpg.Pool, user_id: int, week_start: date, week_end: date
) -> dict:
    totals_query = """
        SELECT
            COUNT(DISTINCT w.id)::INT AS workouts_count,
            COUNT(e.id)::INT AS exercises_count,
            COALESCE(SUM(COALESCE(e.sets, 0) * COALESCE(e.reps, 0)), 0)::INT AS total_reps,
            COALESCE(
                SUM(COALESCE(e.sets, 0) * COALESCE(e.reps, 0) * COALESCE(e.weight, 0)),
                0
            )::DOUBLE PRECISION AS total_volume
        FROM workouts w
        LEFT JOIN exercises e ON e.workout_id = w.id
        WHERE w.user_id = $1
          AND w.session_date >= $2
          AND w.session_date <= $3
    """
    top_exercises_query = """
        SELECT
            INITCAP(LOWER(TRIM(e.name))) AS name,
            COUNT(*)::INT AS count
        FROM exercises e
        JOIN workouts w ON w.id = e.workout_id
        WHERE w.user_id = $1
          AND w.session_date >= $2
          AND w.session_date <= $3
        GROUP BY INITCAP(LOWER(TRIM(e.name)))
        ORDER BY count DESC, name ASC
        LIMIT 5
    """
    async with pool.acquire() as conn:
        totals_row = await conn.fetchrow(totals_query, user_id, week_start, week_end)
        top_rows = await conn.fetch(top_exercises_query, user_id, week_start, week_end)

    if not totals_row:
        return {
            "workouts_count": 0,
            "exercises_count": 0,
            "total_reps": 0,
            "total_volume": 0.0,
            "top_exercises": [],
        }

    return {
        "workouts_count": int(totals_row["workouts_count"] or 0),
        "exercises_count": int(totals_row["exercises_count"] or 0),
        "total_reps": int(totals_row["total_reps"] or 0),
        "total_volume": float(totals_row["total_volume"] or 0.0),
        "top_exercises": [
            {"name": row["name"], "count": int(row["count"])} for row in top_rows
        ],
    }


async def get_journal_entries(
    pool: asyncpg.Pool,
    user_id: int,
    mood: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 200,
) -> list[dict]:
    query = """
        SELECT
            w.id AS workout_id,
            w.session_date,
            w.created_at,
            r.overall_mood,
            r.energy_level,
            r.difficulty,
            r.pain_notes,
            r.personal_notes
        FROM workouts w
        JOIN reflections r ON r.workout_id = w.id
        WHERE w.user_id = $1
          AND ($2::TEXT IS NULL OR r.overall_mood = $2)
          AND ($3::DATE IS NULL OR w.session_date >= $3)
          AND ($4::DATE IS NULL OR w.session_date <= $4)
        ORDER BY w.session_date DESC, w.created_at DESC, w.id DESC
        LIMIT $5
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(query, user_id, mood, start_date, end_date, limit)
    return [dict(row) for row in rows]


async def get_history_rows(
    pool: asyncpg.Pool,
    user_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    exercise_query: str | None = None,
    sort: str = "date_desc",
    limit: int = 300,
) -> list[dict]:
    order_map = {
        "date_desc": "w.session_date DESC, w.created_at DESC, w.id DESC",
        "date_asc": "w.session_date ASC, w.created_at ASC, w.id ASC",
        "exercise_asc": (
            "MIN(LOWER(TRIM(e.name))) ASC NULLS LAST, "
            "w.session_date DESC, w.created_at DESC, w.id DESC"
        ),
        "exercise_desc": (
            "MIN(LOWER(TRIM(e.name))) DESC NULLS LAST, "
            "w.session_date DESC, w.created_at DESC, w.id DESC"
        ),
    }
    order_clause = order_map.get(sort, order_map["date_desc"])
    normalized_query = exercise_query.strip() if exercise_query else None

    query = f"""
        SELECT
            w.id AS workout_id,
            w.session_date,
            w.created_at,
            w.raw_transcript,
            COALESCE(
                json_agg(
                    json_build_object(
                        'name', e.name,
                        'sets', e.sets,
                        'reps', e.reps,
                        'weight', e.weight,
                        'weight_unit', e.weight_unit,
                        'duration_minutes', e.duration_minutes,
                        'distance_km', e.distance_km
                    ) ORDER BY e.id
                ) FILTER (WHERE e.id IS NOT NULL),
                '[]'::json
            ) AS exercises,
            (
                SELECT row_to_json(rf)
                FROM (
                    SELECT
                        overall_mood,
                        energy_level,
                        difficulty,
                        pain_notes,
                        personal_notes
                    FROM reflections
                    WHERE workout_id = w.id
                    LIMIT 1
                ) AS rf
            ) AS reflection
        FROM workouts w
        LEFT JOIN exercises e ON e.workout_id = w.id
        WHERE w.user_id = $1
          AND ($2::DATE IS NULL OR w.session_date >= $2)
          AND ($3::DATE IS NULL OR w.session_date <= $3)
          AND (
              $4::TEXT IS NULL
              OR EXISTS (
                  SELECT 1
                  FROM exercises ex
                  WHERE ex.workout_id = w.id
                    AND LOWER(ex.name) LIKE LOWER($4)
              )
          )
        GROUP BY w.id
        ORDER BY {order_clause}
        LIMIT $5
    """
    like_query = f"%{normalized_query}%" if normalized_query else None
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            query, user_id, start_date, end_date, like_query, limit
        )

    normalized_rows: list[dict] = []
    for row in rows:
        item = dict(row)
        item["exercises"] = _decode_json_if_needed(item.get("exercises"))
        item["reflection"] = _decode_json_if_needed(item.get("reflection"))
        normalized_rows.append(item)
    return normalized_rows


def _calculate_streak_days(dates_desc: list[date]) -> int:
    if not dates_desc:
        return 0

    streak = 1
    current = dates_desc[0]
    for next_date in dates_desc[1:]:
        if next_date == current - timedelta(days=1):
            streak += 1
            current = next_date
            continue
        if next_date == current:
            continue
        break
    return streak


async def get_dashboard_stats(
    pool: asyncpg.Pool, user_id: int, timezone_name: str = "Europe/Kyiv"
) -> dict:
    total_workouts_sql = "SELECT COUNT(*) FROM workouts WHERE user_id = $1"
    total_exercises_sql = """
        SELECT COUNT(*)
        FROM exercises e
        JOIN workouts w ON w.id = e.workout_id
        WHERE w.user_id = $1
    """
    streak_dates_sql = """
        SELECT DISTINCT session_date
        FROM workouts
        WHERE user_id = $1
        ORDER BY session_date DESC
    """
    volume_by_day_sql = """
        SELECT
            w.session_date,
            COALESCE(
                SUM(COALESCE(e.sets, 0) * COALESCE(e.reps, 0) * COALESCE(e.weight, 0)),
                0
            ) AS total_volume
        FROM workouts w
        LEFT JOIN exercises e ON e.workout_id = w.id
        WHERE w.user_id = $1
          AND w.session_date >= $2
          AND w.session_date <= $3
        GROUP BY w.session_date
        ORDER BY w.session_date
    """
    exercise_counts_sql = """
        SELECT
            INITCAP(LOWER(TRIM(e.name))) AS name,
            COUNT(*)::INT AS count
        FROM exercises e
        JOIN workouts w ON w.id = e.workout_id
        WHERE w.user_id = $1
        GROUP BY INITCAP(LOWER(TRIM(e.name)))
        ORDER BY count DESC, name ASC
        LIMIT 10
    """
    rep_prs_sql = """
        SELECT
            INITCAP(LOWER(TRIM(e.name))) AS name,
            MAX(COALESCE(e.reps, 0))::INT AS best_reps,
            MAX(COALESCE(e.sets, 0) * COALESCE(e.reps, 0))::INT AS best_total_reps
        FROM exercises e
        JOIN workouts w ON w.id = e.workout_id
        WHERE w.user_id = $1
        GROUP BY INITCAP(LOWER(TRIM(e.name)))
        ORDER BY best_total_reps DESC, best_reps DESC, name ASC
        LIMIT 10
    """

    tz = ZoneInfo(timezone_name)
    today = datetime.now(tz).date()
    start_date = today - timedelta(days=29)

    async with pool.acquire() as conn:
        total_workouts = int(await conn.fetchval(total_workouts_sql, user_id))
        total_exercises = int(await conn.fetchval(total_exercises_sql, user_id))
        streak_rows = await conn.fetch(streak_dates_sql, user_id)
        volume_rows = await conn.fetch(volume_by_day_sql, user_id, start_date, today)
        exercise_rows = await conn.fetch(exercise_counts_sql, user_id)
        rep_pr_rows = await conn.fetch(rep_prs_sql, user_id)

    distinct_dates_desc = [row["session_date"] for row in streak_rows]
    streak_days = _calculate_streak_days(distinct_dates_desc)

    volume_by_date = {
        row["session_date"]: float(row["total_volume"] or 0.0) for row in volume_rows
    }
    volume_points = []
    cursor = start_date
    while cursor <= today:
        volume_points.append(
            {
                "date": cursor.isoformat(),
                "volume": volume_by_date.get(cursor, 0.0),
            }
        )
        cursor += timedelta(days=1)

    exercise_counts = [
        {"name": row["name"], "count": int(row["count"])} for row in exercise_rows
    ]
    rep_prs = [
        {
            "name": row["name"],
            "best_reps": int(row["best_reps"]),
            "best_total_reps": int(row["best_total_reps"]),
        }
        for row in rep_pr_rows
    ]

    return {
        "total_workouts": total_workouts,
        "total_exercises": total_exercises,
        "current_streak_days": streak_days,
        "volume_points": volume_points,
        "exercise_counts": exercise_counts,
        "rep_prs": rep_prs,
    }
