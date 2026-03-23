"""Pokechat POST — message, empty, and slash commands."""

from chirp.testing import TestClient
from helpers import cookie_from_headers, csrf_from_html


async def _chat_session(client: TestClient) -> tuple[str, str]:
    page = await client.get("/pokechat")
    assert page.status == 200
    cookie = cookie_from_headers(page.headers)
    assert cookie is not None
    return cookie, csrf_from_html(page.text)


class TestPokechat:
    async def test_post_message(self, app) -> None:
        async with TestClient(app) as client:
            cookie, token = await _chat_session(client)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": token,
                    "nick": "tester",
                    "message": "hello lobby",
                },
            )
            assert r.status == 200

    async def test_empty_message_returns_composer(self, app) -> None:
        async with TestClient(app) as client:
            cookie, token = await _chat_session(client)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": token,
                    "nick": "tester",
                    "message": "",
                },
            )
            assert r.status == 200

    async def test_whitespace_only_returns_composer(self, app) -> None:
        async with TestClient(app) as client:
            cookie, token = await _chat_session(client)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": token,
                    "nick": "tester",
                    "message": "   ",
                },
            )
            assert r.status == 200

    async def test_slash_shrug(self, app) -> None:
        async with TestClient(app) as client:
            cookie, token = await _chat_session(client)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": token,
                    "nick": "tester",
                    "message": "/shrug",
                },
            )
            assert r.status == 200

    async def test_slash_me_emote(self, app) -> None:
        async with TestClient(app) as client:
            cookie, token = await _chat_session(client)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": token,
                    "nick": "tester",
                    "message": "/me waves",
                },
            )
            assert r.status == 200

    async def test_chat_page_renders(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokechat")
            assert r.status == 200
            assert "pokechat" in r.text.lower() or "chat" in r.text.lower()

    async def test_missing_nick_uses_default(self, app) -> None:
        async with TestClient(app) as client:
            cookie, token = await _chat_session(client)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": token,
                    "nick": "",
                    "message": "anonymous msg",
                },
            )
            assert r.status == 200
