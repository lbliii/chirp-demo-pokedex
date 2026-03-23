"""CSRF middleware enforcement — POSTs without a valid token get 403."""

from chirp.testing import TestClient
from helpers import cookie_from_headers


class TestCSRF:
    async def test_team_add_without_token_rejected(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/team")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie},
                data={"pokemon_id": "25"},
            )
            assert r.status == 403

    async def test_chat_post_without_token_rejected(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/pokechat")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={"nick": "tester", "message": "hello"},
            )
            assert r.status == 403

    async def test_register_without_token_rejected(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/register")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/register",
                headers={"Cookie": cookie},
                data={
                    "username": "hacker",
                    "display_name": "H",
                    "password": "password123",
                    "password_confirm": "password123",
                },
            )
            assert r.status == 403

    async def test_bogus_token_rejected(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/team")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie},
                data={"_csrf_token": "bogus-token-value", "pokemon_id": "25"},
            )
            assert r.status == 403
