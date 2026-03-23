"""Shared test utilities — cookie/CSRF extraction and session helpers."""

from __future__ import annotations

import re
from collections.abc import Iterable

from chirp.testing import TestClient


def cookie_from_headers(headers: Iterable[tuple[str, str]]) -> str | None:
    """Extract the first ``name=value`` segment from a ``Set-Cookie`` header."""
    for hname, hvalue in headers:
        if hname.lower() == "set-cookie" and "=" in hvalue:
            return hvalue.split(";", maxsplit=1)[0].strip()
    return None


def csrf_from_html(text: str) -> str:
    """Extract the CSRF token from a rendered page's hidden input."""
    m = re.search(r'name="_csrf_token" value="([^"]+)"', text)
    return m.group(1) if m else ""


async def session_with_csrf(
    client: TestClient,
    path: str = "/team",
) -> tuple[str, str]:
    """Visit *path*, return ``(cookie, csrf_token)``."""
    page = await client.get(path)
    cookie = cookie_from_headers(page.headers)
    assert cookie is not None, "session Set-Cookie missing"
    return cookie, csrf_from_html(page.text)


async def fresh_csrf(client: TestClient, cookie: str, path: str = "/team") -> str:
    """Re-GET *path* with an existing session to obtain a fresh CSRF token."""
    page = await client.get(path, headers={"Cookie": cookie})
    new_cookie = cookie_from_headers(page.headers)
    if new_cookie:
        cookie = new_cookie
    return csrf_from_html(page.text)


async def register_user(
    client: TestClient,
    username: str = "testuser",
    password: str = "password123",
    display_name: str = "Test User",
) -> str:
    """Register a new user, return session cookie."""
    page = await client.get("/register")
    cookie = cookie_from_headers(page.headers)
    assert cookie is not None
    r = await client.post(
        "/register",
        headers={"Cookie": cookie},
        data={
            "_csrf_token": csrf_from_html(page.text),
            "username": username,
            "display_name": display_name,
            "password": password,
            "password_confirm": password,
        },
    )
    assert r.status in (302, 303)
    return cookie_from_headers(r.headers) or cookie


async def login_user(
    client: TestClient,
    username: str = "testuser",
    password: str = "password123",
) -> str:
    """Log in an existing user, return session cookie."""
    page = await client.get("/login")
    cookie = cookie_from_headers(page.headers)
    assert cookie is not None
    r = await client.post(
        "/login",
        headers={"Cookie": cookie},
        data={
            "_csrf_token": csrf_from_html(page.text),
            "username": username,
            "password": password,
            "next": "/",
        },
    )
    assert r.status in (302, 303)
    return cookie_from_headers(r.headers) or cookie
