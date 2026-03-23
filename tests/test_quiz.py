"""Quiz routes and scoring helpers."""

import re

from chirp.testing import TestClient

from chirp_demo_pokedex.quiz import points_for_correct


def _csrf_from_text(text: str) -> str:
    m = re.search(r'name="_csrf_token" value="([^"]+)"', text)
    return m.group(1) if m else ""


async def test_points_for_correct() -> None:
    assert points_for_correct(0) == 10
    assert points_for_correct(1) == 15
    assert points_for_correct(5) == 35


class TestQuizPages:
    async def test_quiz_get_ok(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/quiz")
            assert r.status == 200
            assert "Who's That" in r.text or "Pokémon" in r.text

    async def test_quiz_leaderboard_get_ok(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/quiz/leaderboard")
            assert r.status == 200
            assert "leaderboard" in r.text.lower()

    async def test_quiz_answer_htmx_returns_fragment(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/quiz")
            csrf = _csrf_from_text(page.text)
            cookie = None
            for hname, hvalue in page.headers:
                if hname.lower() == "set-cookie" and "=" in hvalue:
                    cookie = hvalue.split(";", maxsplit=1)[0].strip()
                    break
            assert cookie is not None
            m = re.search(r'name="choice_id" value="(\d+)"', page.text)
            assert m is not None, "expected a choice_id field"
            choice_id = m.group(1)
            r = await client.post(
                "/quiz/answer",
                headers={"Cookie": cookie, "HX-Request": "true"},
                data={"_csrf_token": csrf, "choice_id": choice_id},
            )
            assert r.status == 200
            assert "quiz-arena" in r.text or "CORRECT" in r.text or "WRONG" in r.text
