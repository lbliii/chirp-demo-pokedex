"""SQLite-backed users and team rosters for session auth."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from chirp.security.passwords import hash_password

# Session key — owned here, imported by app.py.
TEAM_KEY = "team_party"

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,32}$")


@dataclass(frozen=True, slots=True)
class AppUser:
    """Satisfies Chirp ``User`` protocol (id + is_authenticated + name for templates)."""

    id: str
    username: str
    name: str
    password_hash: str
    is_authenticated: bool = True


@dataclass(frozen=True, slots=True)
class UserRow:
    id: int
    username: str
    password_hash: str
    display_name: str
    created_at: int


def validate_username(raw: str) -> str | None:
    s = (raw or "").strip()
    if not _USERNAME_RE.match(s):
        return None
    return s


def validate_display_name(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) > 64:
        s = s[:64]
    return s or "Trainer"


def validate_password(raw: str) -> str | None:
    s = raw or ""
    if len(s) < 8:
        return None
    if len(s) > 128:
        return None
    return s


def row_to_user(row: UserRow) -> AppUser:
    return AppUser(
        id=str(row.id),
        username=row.username,
        name=row.display_name,
        password_hash=row.password_hash,
    )


async def fetch_user_by_id(db, user_id: str) -> AppUser | None:
    try:
        uid = int(user_id)
    except ValueError:
        return None
    row = await db.fetch_one(
        UserRow,
        "SELECT id, username, password_hash, display_name, created_at FROM users WHERE id = ?",
        uid,
    )
    return None if row is None else row_to_user(row)


async def fetch_user_by_username(db, username: str) -> UserRow | None:
    u = (username or "").strip()
    if not u:
        return None
    return await db.fetch_one(
        UserRow,
        (
            "SELECT id, username, password_hash, display_name, created_at "
            "FROM users WHERE username = ? COLLATE NOCASE"
        ),
        u,
    )


async def display_name_taken(db, display_name: str, *, exclude_user_id: int | None = None) -> bool:
    dn = (display_name or "").strip()
    if not dn:
        return False
    if exclude_user_id is not None:
        row = await db.fetch_val(
            "SELECT 1 FROM users WHERE display_name = ? COLLATE NOCASE AND id != ?",
            dn,
            exclude_user_id,
        )
    else:
        row = await db.fetch_val(
            "SELECT 1 FROM users WHERE display_name = ? COLLATE NOCASE",
            dn,
        )
    return row is not None


async def create_user(db, *, username: str, password: str, display_name: str) -> AppUser:
    pw = validate_password(password)
    if pw is None:
        msg = "invalid password"
        raise ValueError(msg)
    un = validate_username(username)
    if un is None:
        msg = "invalid username"
        raise ValueError(msg)
    dn = validate_display_name(display_name)
    ph = hash_password(pw)
    created = int(time.time() * 1000)
    await db.execute(
        "INSERT INTO users (username, password_hash, display_name, created_at) VALUES (?, ?, ?, ?)",
        un,
        ph,
        dn,
        created,
    )
    row_id = await db.fetch_val("SELECT last_insert_rowid()", as_type=int)
    if row_id is None:
        msg = "failed to read new user id"
        raise RuntimeError(msg)
    row = await db.fetch_one(
        UserRow,
        "SELECT id, username, password_hash, display_name, created_at FROM users WHERE id = ?",
        row_id,
    )
    if row is None:
        msg = "user row missing after insert"
        raise RuntimeError(msg)
    return row_to_user(row)


def normalize_party(raw: object) -> list[int | None]:
    """Coerce any list-like value into a fixed 6-slot party (int | None per slot)."""
    out: list[int | None] = [None] * 6
    if not isinstance(raw, list):
        return out
    for i, x in enumerate(raw[:6]):
        if x is None:
            out[i] = None
        elif isinstance(x, int) and x > 0:
            out[i] = x
        elif isinstance(x, str) and x.isdigit():
            out[i] = int(x)
    return out


def party_to_json(party: list[int | None]) -> str:
    return json.dumps(normalize_party(party))


def json_to_party(raw: str) -> list[int | None]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [None] * 6
    if not isinstance(data, list):
        return [None] * 6
    return normalize_party(data)


async def fetch_user_by_display_name(db, display_name: str) -> UserRow | None:
    dn = (display_name or "").strip()
    if not dn:
        return None
    return await db.fetch_one(
        UserRow,
        (
            "SELECT id, username, password_hash, display_name, created_at "
            "FROM users WHERE display_name = ? COLLATE NOCASE"
        ),
        dn,
    )


async def load_roster_party(db, user_id: int) -> list[int | None] | None:
    raw = await db.fetch_val(
        "SELECT party_json FROM team_roster WHERE user_id = ?",
        user_id,
    )
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    return json_to_party(raw)


async def save_roster_party(db, user_id: int, party: list[int | None]) -> None:
    now = int(time.time() * 1000)
    await db.execute(
        """
        INSERT INTO team_roster (user_id, party_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            party_json = excluded.party_json,
            updated_at = excluded.updated_at
        """,
        user_id,
        party_to_json(party),
        now,
    )
