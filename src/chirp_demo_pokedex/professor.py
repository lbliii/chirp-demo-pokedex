"""Ollama streaming + Professor system prompt."""

from __future__ import annotations

import json
import os
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

from chirp_demo_pokedex.pokemon import retrieve_for_rag

OLLAMA_BASE = os.environ.get("OLLAMA_BASE", "http://127.0.0.1:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.1:8b")
PROFESSOR_ENABLED = os.environ.get("PROFESSOR_ENABLED", "true").lower() in (
    "1",
    "true",
    "yes",
)


PROFESSOR_SYSTEM = """You are the Pokédex Professor. Answer using ONLY the Pokémon records \
provided in the context block below. Cite species by #id and name. If the answer is not in \
the data, say you do not have that information in this Pokédex. Be concise."""


async def ollama_chat_stream(
    client: httpx.AsyncClient,
    *,
    model: str,
    messages: list[dict[str, Any]],
) -> AsyncIterator[str]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": {"num_ctx": 4096, "temperature": 0.3},
    }
    async with client.stream("POST", "/api/chat", json=payload) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.strip():
                continue
            chunk = json.loads(line)
            if "error" in chunk:
                yield f"\n\nOllama error: {chunk['error']}"
                return
            token = chunk.get("message", {}).get("content", "")
            if token:
                yield token


@dataclass(frozen=True, slots=True)
class ProfessorTurn:
    id: int
    user_id: int
    created_at: int
    question: str
    answer: str


async def recent_professor_turns(db, user_id: int, limit: int = 12) -> list[ProfessorTurn]:
    rows = await db.fetch(
        ProfessorTurn,
        """
        SELECT id, user_id, created_at, question, answer
        FROM professor_turn
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        user_id,
        limit,
    )
    return list(reversed(rows))


async def insert_professor_turn(db, user_id: int, question: str, answer: str) -> None:
    created = int(time.time() * 1000)
    await db.execute(
        "INSERT INTO professor_turn (user_id, created_at, question, answer) VALUES (?, ?, ?, ?)",
        user_id,
        created,
        question.strip(),
        answer,
    )


def turns_to_chat_history(turns: list[ProfessorTurn]) -> list[dict[str, Any]]:
    """Flatten stored Q/A into Ollama message list (user / assistant alternation)."""
    out: list[dict[str, Any]] = []
    for t in turns:
        out.append({"role": "user", "content": t.question})
        out.append({"role": "assistant", "content": t.answer})
    return out


async def build_professor_messages(
    db,
    user_question: str,
    *,
    prior_messages: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    _rows, context_text = await retrieve_for_rag(db, user_question, limit=22)
    ctx_block = context_text if context_text.strip() else "(no matching rows — say so)"
    system = f"{PROFESSOR_SYSTEM}\n\n--- CONTEXT ---\n{ctx_block}\n--- END ---"
    msgs: list[dict[str, Any]] = [{"role": "system", "content": system}]
    if prior_messages:
        for m in prior_messages[-16:]:
            role = m.get("role")
            content = m.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                msgs.append({"role": role, "content": content.strip()})
    msgs.append({"role": "user", "content": user_question.strip()})
    return msgs


async def ollama_health(client: httpx.AsyncClient) -> bool:
    try:
        r = await client.get("/api/tags", timeout=5.0)
        return r.status_code == 200
    except httpx.HTTPError, OSError:
        return False
