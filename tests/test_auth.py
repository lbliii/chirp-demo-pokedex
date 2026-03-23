"""Register, login, logout, and authenticated team persistence."""

from chirp.testing import TestClient
from helpers import (
    cookie_from_headers,
    csrf_from_html,
    login_user,
    register_user,
)

# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


class TestRegister:
    async def test_register_redirects_home(self, app) -> None:
        async with TestClient(app) as client:
            cookie = await register_user(client, username="reg1")
            assert cookie

    async def test_register_duplicate_username(self, app) -> None:
        async with TestClient(app) as client:
            await register_user(client, username="dup_user")
            page = await client.get("/register")
            cookie2 = cookie_from_headers(page.headers)
            assert cookie2 is not None
            r = await client.post(
                "/register",
                headers={"Cookie": cookie2},
                data={
                    "_csrf_token": csrf_from_html(page.text),
                    "username": "dup_user",
                    "display_name": "Dup",
                    "password": "password123",
                    "password_confirm": "password123",
                },
            )
            assert r.status == 200
            assert "already taken" in r.text.lower()

    async def test_register_password_mismatch(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/register")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/register",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": csrf_from_html(page.text),
                    "username": "mismatch",
                    "display_name": "M",
                    "password": "password123",
                    "password_confirm": "wrong456789",
                },
            )
            assert r.status == 200
            assert "do not match" in r.text.lower()

    async def test_register_short_password(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/register")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/register",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": csrf_from_html(page.text),
                    "username": "shortpw",
                    "display_name": "S",
                    "password": "abc",
                    "password_confirm": "abc",
                },
            )
            assert r.status == 200
            assert "8" in r.text  # "8-128 characters"


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------


class TestLogin:
    async def test_login_success_redirects(self, app) -> None:
        async with TestClient(app) as client:
            await register_user(client, username="loginok")
            cookie = await login_user(client, username="loginok")
            assert cookie

    async def test_login_bad_password(self, app) -> None:
        async with TestClient(app) as client:
            await register_user(client, username="badpw")
            page = await client.get("/login")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/login",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": csrf_from_html(page.text),
                    "username": "badpw",
                    "password": "wrong",
                    "next": "/",
                },
            )
            assert r.status == 200
            assert "Invalid" in r.text

    async def test_login_nonexistent_user(self, app) -> None:
        async with TestClient(app) as client:
            page = await client.get("/login")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            r = await client.post(
                "/login",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": csrf_from_html(page.text),
                    "username": "ghost",
                    "password": "password123",
                    "next": "/",
                },
            )
            assert r.status == 200
            assert "Invalid" in r.text


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------


class TestLogout:
    async def test_logout_redirects_home(self, app) -> None:
        async with TestClient(app) as client:
            await register_user(client, username="logout_user")
            cookie = await login_user(client, username="logout_user")
            page = await client.get("/team", headers={"Cookie": cookie})
            cookie = cookie_from_headers(page.headers) or cookie
            csrf_tok = csrf_from_html(page.text)
            r = await client.post(
                "/logout",
                headers={"Cookie": cookie},
                data={"_csrf_token": csrf_tok},
            )
            assert r.status in (302, 303)
            loc = dict(r.headers).get("location", "")
            assert loc == "/"


# ---------------------------------------------------------------------------
# Authenticated team persistence
# ---------------------------------------------------------------------------


class TestAuthTeam:
    async def test_guest_party_merges_on_register(self, app) -> None:
        """Add a Pokémon as guest, register -> party should persist."""
        async with TestClient(app) as client:
            page = await client.get("/team")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            csrf_tok = csrf_from_html(page.text)
            r1 = await client.post(
                "/team/add",
                headers={
                    "Cookie": cookie,
                    "HX-Request": "true",
                    "HX-Target": "team-panel",
                },
                data={"_csrf_token": csrf_tok, "pokemon_id": "25"},
            )
            cookie = cookie_from_headers(r1.headers) or cookie
            assert "pikachu" in r1.text.lower()
            reg_page = await client.get("/register", headers={"Cookie": cookie})
            cookie = cookie_from_headers(reg_page.headers) or cookie
            r2 = await client.post(
                "/register",
                headers={"Cookie": cookie},
                data={
                    "_csrf_token": csrf_from_html(reg_page.text),
                    "username": "merge_test",
                    "display_name": "Merge",
                    "password": "password123",
                    "password_confirm": "password123",
                },
            )
            cookie = cookie_from_headers(r2.headers) or cookie
            team = await client.get("/team", headers={"Cookie": cookie})
            assert team.status == 200
            assert "pikachu" in team.text.lower()
