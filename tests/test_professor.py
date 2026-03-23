"""Professor page — renders without crashing regardless of PROFESSOR_ENABLED.

PROFESSOR_ENABLED is a module-level constant read at import time, so the
conftest monkeypatch may not flip it reliably. Tests assert the POST
returns 200 without crashing, regardless of which branch executes.
"""

from chirp.testing import TestClient
from helpers import cookie_from_headers, csrf_from_html


class TestProfessor:
    async def test_page_renders(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/professor")
            assert r.status == 200
            assert "professor" in r.text.lower()

    async def test_ask_with_question(self, app) -> None:
        """POST returns 200 whether professor is disabled or scaffolds SSE."""
        async with TestClient(app) as client:
            page = await client.get("/professor")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/professor/ask",
                headers={"Cookie": cookie, "HX-Request": "true"},
                data={"_csrf_token": csrf_from_html(page.text), "message": "What is Pikachu?"},
            )
            assert r.status == 200
            text = r.text.lower()
            assert "disabled" in text or "pikachu" in text

    async def test_ask_empty_message(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/professor")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/professor/ask",
                headers={"Cookie": cookie, "HX-Request": "true"},
                data={"_csrf_token": csrf_from_html(page.text), "message": ""},
            )
            assert r.status == 200
