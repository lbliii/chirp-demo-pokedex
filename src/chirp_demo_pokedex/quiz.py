"""Who's That Pokémon? — round picking, scoring, and leaderboard."""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass

from chirp_demo_pokedex.pokemon import Pokemon

# Session keys — owned here, imported by app.py.
QUIZ_ANSWER_ID = "quiz_answer_id"
QUIZ_CHOICES = "quiz_choices"
QUIZ_SCORE = "quiz_score"
QUIZ_STREAK = "quiz_streak"
QUIZ_ROUND = "quiz_round"
QUIZ_LOCKED = "quiz_locked"
QUIZ_LAST_CORRECT = "quiz_last_correct"
QUIZ_POINTS_EARNED = "quiz_points_earned"


@dataclass(frozen=True, slots=True)
class QuizRound:
    """One question: correct id + four shuffled choices (id, name)."""

    answer_id: int
    choices: list[dict[str, object]]


@dataclass(frozen=True, slots=True)
class ScoreSnapshot:
    session_score: int
    session_streak: int
    best_score: int
    best_streak: int
    total_correct: int
    total_answered: int


@dataclass(frozen=True, slots=True)
class LeaderRow:
    rank: int
    user_id: int
    display_name: str
    best_score: int
    best_streak: int
    accuracy_values: list[int]


@dataclass(frozen=True, slots=True)
class _QuizScoreRow:
    id: int
    user_id: int
    best_score: int
    best_streak: int
    games_played: int
    total_correct: int
    total_answered: int
    recent_json: str
    updated_at: int


@dataclass(frozen=True, slots=True)
class _LeaderQueryRow:
    user_id: int
    display_name: str
    best_score: int
    best_streak: int
    recent_json: str


@dataclass(frozen=True, slots=True)
class _IdName:
    id: int
    name: str


def points_for_correct(streak_before: int) -> int:
    """Points for a correct answer; streak_before is the current streak before this hit."""
    return 10 + streak_before * 5


def check_answer(answer_id: int, choice_id: int) -> bool:
    return answer_id == choice_id


async def pick_round(db) -> QuizRound:
    """Pick a random Pokémon and three distractors (prefer same generation)."""
    answer = await db.fetch_one(
        Pokemon,
        "SELECT * FROM pokemon ORDER BY RANDOM() LIMIT 1",
    )
    if answer is None:
        msg = "pokemon table is empty"
        raise RuntimeError(msg)

    gen = answer.generation
    same_gen = await db.fetch(
        _IdName,
        "SELECT id, name FROM pokemon WHERE generation = ? AND id != ? ORDER BY RANDOM() LIMIT 10",
        gen,
        answer.id,
    )
    pool: list[_IdName] = list(same_gen)
    if len(pool) < 3:
        extra = await db.fetch(
            _IdName,
            "SELECT id, name FROM pokemon WHERE id != ? ORDER BY RANDOM() LIMIT 20",
            answer.id,
        )
        seen = {answer.id, *(r.id for r in pool)}
        for row in extra:
            if row.id in seen:
                continue
            pool.append(row)
            seen.add(row.id)
            if len(pool) >= 3:
                break

    if len(pool) < 3:
        msg = "not enough pokemon for a quiz round"
        raise RuntimeError(msg)

    random.shuffle(pool)
    picked = pool[:3]
    choices_raw: list[dict[str, object]] = [
        {"id": answer.id, "name": answer.name},
        *[{"id": p.id, "name": p.name} for p in picked],
    ]
    random.shuffle(choices_raw)
    return QuizRound(answer_id=answer.id, choices=choices_raw)


def _parse_recent(raw: str) -> list[int]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out: list[int] = []
    for x in data[-10:]:
        if x in (0, 1):
            out.append(int(x))
        elif isinstance(x, bool):
            out.append(1 if x else 0)
    return out


def _recent_to_sparkline(bits: list[int]) -> list[int]:
    """Map recent correct/wrong bits to numeric values for ascii_sparkline."""
    if not bits:
        return [1, 1]
    return [8 if b else 1 for b in bits]


async def update_score(
    db,
    user_id: int,
    *,
    correct: bool,
    session_score: int,
    session_streak: int,
) -> ScoreSnapshot:
    """Persist aggregate stats and recent answer bits for authenticated users."""
    now = int(time.time() * 1000)
    row = await db.fetch_one(
        _QuizScoreRow,
        "SELECT * FROM quiz_score WHERE user_id = ?",
        user_id,
    )
    add_correct = 1 if correct else 0
    add_answered = 1

    if row is None:
        recent: list[int] = [add_correct]
        await db.execute(
            (
                "INSERT INTO quiz_score (user_id, best_score, best_streak, games_played, "
                "total_correct, total_answered, recent_json, updated_at, "
                "last_session_score, last_session_streak) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            user_id,
            session_score,
            session_streak,
            1,
            add_correct,
            add_answered,
            json.dumps(recent),
            now,
            session_score,
            session_streak,
        )
        return ScoreSnapshot(
            session_score=session_score,
            session_streak=session_streak,
            best_score=session_score,
            best_streak=session_streak,
            total_correct=add_correct,
            total_answered=add_answered,
        )

    recent = _parse_recent(row.recent_json)
    recent.append(add_correct)
    recent = recent[-10:]

    new_best_score = max(row.best_score, session_score)
    new_best_streak = max(row.best_streak, session_streak)
    tot_c = row.total_correct + add_correct
    tot_a = row.total_answered + add_answered

    await db.execute(
        (
            "UPDATE quiz_score SET best_score = ?, best_streak = ?, "
            "games_played = games_played + 1, "
            "total_correct = ?, total_answered = ?, recent_json = ?, updated_at = ?, "
            "last_session_score = ?, last_session_streak = ? "
            "WHERE user_id = ?"
        ),
        new_best_score,
        new_best_streak,
        tot_c,
        tot_a,
        json.dumps(recent),
        now,
        session_score,
        session_streak,
        user_id,
    )

    return ScoreSnapshot(
        session_score=session_score,
        session_streak=session_streak,
        best_score=new_best_score,
        best_streak=new_best_streak,
        total_correct=tot_c,
        total_answered=tot_a,
    )


@dataclass(frozen=True, slots=True)
class _SessionStateRow:
    last_session_score: int
    last_session_streak: int


async def restore_session_state(db, user_id: int) -> tuple[int, int]:
    """Return (score, streak) from the last persisted session, or (0, 0)."""
    row = await db.fetch_one(
        _SessionStateRow,
        "SELECT last_session_score, last_session_streak FROM quiz_score WHERE user_id = ?",
        user_id,
    )
    if row is None:
        return 0, 0
    return row.last_session_score, row.last_session_streak


async def leaderboard(db, limit: int = 10) -> list[LeaderRow]:
    rows = await db.fetch(
        _LeaderQueryRow,
        (
            "SELECT qs.user_id AS user_id, u.display_name AS display_name, "
            "qs.best_score AS best_score, qs.best_streak AS best_streak, "
            "qs.recent_json AS recent_json "
            "FROM quiz_score qs JOIN users u ON u.id = qs.user_id "
            "ORDER BY qs.best_score DESC, qs.updated_at DESC LIMIT ?"
        ),
        limit,
    )
    out: list[LeaderRow] = []
    for i, r in enumerate(rows, start=1):
        bits = _parse_recent(r.recent_json)
        out.append(
            LeaderRow(
                rank=i,
                user_id=r.user_id,
                display_name=r.display_name,
                best_score=r.best_score,
                best_streak=r.best_streak,
                accuracy_values=_recent_to_sparkline(bits),
            ),
        )
    return out
