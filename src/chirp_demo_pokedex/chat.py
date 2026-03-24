"""Pokechat persistence, presence tracking, and SSE fan-out."""

from __future__ import annotations

import asyncio
import html
import time
from dataclasses import dataclass
from datetime import UTC, datetime

MAX_NICK = 48
MAX_BODY = 2000

NICK_PALETTE = (
    "#e57373",
    "#64b5f6",
    "#81c784",
    "#ffb74d",
    "#ba68c8",
    "#4dd0e1",
    "#fff176",
    "#a1887f",
    "#f06292",
    "#aed581",
    "#90a4ae",
    "#7986cb",
    "#4db6ac",
    "#ff8a65",
)

SLASH_MACROS: dict[str, str] = {
    "/shrug": r"¯\_(ツ)_/¯",
    "/tableflip": "(╯°□°)╯︵ ┻━┻",
    "/unflip": "┬─┬ノ( º _ ºノ)",
    "/lenny": "( ͡° ͜ʖ ͡°)",
}


def nick_color(nick: str) -> str:
    h = 0
    for ch in nick:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return NICK_PALETTE[h % len(NICK_PALETTE)]


# ---------------------------------------------------------------------------
# SSE event wrapper — queues carry tagged events, not just message IDs
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SSEPayload:
    """Queued item for SSE fan-out."""

    event: str  # "message", "system", "presence"
    data: str  # pre-rendered HTML


@dataclass(frozen=True, slots=True)
class PresenceInfo:
    nick: str
    color: str
    joined_at: int


_subscribers: dict[asyncio.Queue[SSEPayload], PresenceInfo] = {}


async def _broadcast(payload: SSEPayload) -> None:
    for q in list(_subscribers):
        await q.put(payload)


def online_users() -> list[PresenceInfo]:
    seen: dict[str, PresenceInfo] = {}
    for info in _subscribers.values():
        key = info.nick.lower()
        if key not in seen or info.joined_at < seen[key].joined_at:
            seen[key] = info
    return sorted(seen.values(), key=lambda p: p.nick.lower())


def online_count() -> int:
    return len({info.nick.lower() for info in _subscribers.values()})


def format_presence_html(users: list[PresenceInfo] | None = None) -> str:
    if users is None:
        users = online_users()
    if not users:
        return '<p class="chirpui-text-muted chirpui-font-sm">No one here yet</p>'
    parts: list[str] = []
    for u in users:
        esc_nick = html.escape(u.nick, quote=True)
        parts.append(
            f'<div class="pokechat-userlist__user">'
            f'<span class="pokechat-userlist__dot" style="background:{u.color}"></span>'
            f'<span class="pokechat-userlist__nick" style="color:{u.color}">{esc_nick}</span>'
            f"</div>"
        )
    return "\n".join(parts)


async def subscribe(nick: str) -> asyncio.Queue[SSEPayload]:
    color = nick_color(nick)
    info = PresenceInfo(nick=nick, color=color, joined_at=int(time.time() * 1000))
    q: asyncio.Queue[SSEPayload] = asyncio.Queue()
    _subscribers[q] = info

    esc = html.escape(nick, quote=True)
    await _broadcast(
        SSEPayload(
            event="system",
            data=_system_line(f'<span style="color:{color}">{esc}</span> joined the chat'),
        )
    )
    await _broadcast(SSEPayload(event="presence", data=format_presence_html()))
    return q


async def unsubscribe(q: asyncio.Queue[SSEPayload]) -> None:
    info = _subscribers.pop(q, None)
    if info is None:
        return
    esc = html.escape(info.nick, quote=True)
    await _broadcast(
        SSEPayload(
            event="system",
            data=_system_line(f'<span style="color:{info.color}">{esc}</span> left the chat'),
        )
    )
    await _broadcast(SSEPayload(event="presence", data=format_presence_html()))


async def publish_message(msg: ChatMessage) -> None:
    color = nick_color(msg.nick)
    line_html = format_chat_line_html(msg, color)
    await _broadcast(SSEPayload(event="message", data=line_html))


async def publish_emote(msg: ChatMessage) -> None:
    color = nick_color(msg.nick)
    line_html = format_emote_line_html(msg, color)
    await _broadcast(SSEPayload(event="message", data=line_html))


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChatMessage:
    id: int
    created_at: int
    nick: str
    body: str
    user_id: int | None = None


def sanitize_nick(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) > MAX_NICK:
        s = s[:MAX_NICK]
    return s or "anon"


def sanitize_body(raw: str) -> str:
    s = (raw or "").strip()
    if len(s) > MAX_BODY:
        s = s[:MAX_BODY]
    return s


# ---------------------------------------------------------------------------
# Slash command parsing
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParsedMessage:
    body: str
    is_emote: bool


def parse_slash_command(body: str) -> ParsedMessage:
    if body.startswith("/me ") and len(body) > 4:
        return ParsedMessage(body=body[4:], is_emote=True)

    for cmd, macro in SLASH_MACROS.items():
        if body == cmd:
            return ParsedMessage(body=macro, is_emote=False)
        if body.startswith(cmd + " "):
            rest = body[len(cmd) :].strip()
            return ParsedMessage(body=f"{rest} {macro}" if rest else macro, is_emote=False)

    return ParsedMessage(body=body, is_emote=False)


# ---------------------------------------------------------------------------
# Database operations
# ---------------------------------------------------------------------------


async def insert_message(db, nick: str, body: str, *, user_id: int | None = None) -> int:
    created_at = int(time.time() * 1000)
    await db.execute(
        "INSERT INTO chat_message (created_at, nick, body, user_id) VALUES (?, ?, ?, ?)",
        created_at,
        nick,
        body,
        user_id,
    )
    row_id = await db.fetch_val("SELECT last_insert_rowid()", as_type=int)
    if row_id is None:
        msg = "failed to read chat_message row id"
        raise RuntimeError(msg)
    return row_id


async def fetch_message(db, message_id: int) -> ChatMessage | None:
    return await db.fetch_one(
        ChatMessage,
        "SELECT * FROM chat_message WHERE id = ?",
        message_id,
    )


async def recent_messages(db, limit: int = 80) -> list[ChatMessage]:
    return await db.fetch(
        ChatMessage,
        "SELECT * FROM (SELECT * FROM chat_message ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
        limit,
    )


# ---------------------------------------------------------------------------
# HTML line formatters
# ---------------------------------------------------------------------------


def _ts_now() -> str:
    return datetime.now(tz=UTC).strftime("%H:%M")


def _ts_from_ms(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC).strftime("%H:%M")


def _system_line(inner_html: str) -> str:
    ts = _ts_now()
    return (
        f'<div class="pokechat-line pokechat-line--system">'
        f'<span class="pokechat-ts">[{ts}]</span> '
        f'<span class="pokechat-system">{inner_html}</span></div>'
    )


def format_chat_line_html(msg: ChatMessage, color: str | None = None) -> str:
    nick = html.escape(msg.nick, quote=True)
    body = html.escape(msg.body, quote=True)
    ts = _ts_from_ms(msg.created_at)
    c = color or nick_color(msg.nick)
    return (
        f'<div class="pokechat-line" data-msg-id="{msg.id}">'
        f'<span class="pokechat-ts">[{ts}]</span> '
        f'<span class="pokechat-nick" style="color:{c}">&lt;{nick}&gt;</span> '
        f'<span class="pokechat-body">{body}</span></div>'
    )


def format_emote_line_html(msg: ChatMessage, color: str | None = None) -> str:
    nick = html.escape(msg.nick, quote=True)
    body = html.escape(msg.body, quote=True)
    ts = _ts_from_ms(msg.created_at)
    c = color or nick_color(msg.nick)
    return (
        f'<div class="pokechat-line pokechat-line--emote" data-msg-id="{msg.id}">'
        f'<span class="pokechat-ts">[{ts}]</span> '
        f'<span class="pokechat-emote" style="color:{c}">* {nick} {body}</span></div>'
    )


HELP_TEXT = (
    "/me &lt;action&gt; — emote (e.g. /me waves hello)\n"
    "/shrug — ¯\\_(ツ)_/¯\n"
    "/tableflip — (╯°□°)╯︵ ┻━┻\n"
    "/unflip — ┬─┬ノ( º _ ºノ)\n"
    "/lenny — ( ͡° ͜ʖ ͡°)\n"
    "/help — this message"
)
