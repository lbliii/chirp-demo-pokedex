"""Team builder — add, remove, reorder, and toast responses."""

from chirp.testing import (
    TestClient,
    assert_fragment_contains,
    assert_is_fragment,
)
from helpers import (
    cookie_from_headers,
    fresh_csrf,
    session_with_csrf,
)

_HX_PANEL = {"HX-Request": "true", "HX-Target": "team-panel"}
_HX_TOAST = {"HX-Request": "true", "HX-Target": "party-toast"}


# ---------------------------------------------------------------------------
# Plain POST (no htmx) — redirects
# ---------------------------------------------------------------------------


class TestTeamAddRedirect:
    async def test_add_success_redirects(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert r.status in (302, 303)
            loc = dict(r.headers).get("location", "")
            assert "notice=added" in loc

    async def test_add_invalid_redirects(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie},
                data={"_csrf_token": csrf, "pokemon_id": "abc"},
            )
            assert r.status in (302, 303)
            loc = dict(r.headers).get("location", "")
            assert "notice=invalid" in loc

    async def test_add_notfound_redirects(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie},
                data={"_csrf_token": csrf, "pokemon_id": "99999"},
            )
            assert r.status in (302, 303)
            loc = dict(r.headers).get("location", "")
            assert "notice=notfound" in loc


# ---------------------------------------------------------------------------
# htmx POST targeting team-panel — returns fragment
# ---------------------------------------------------------------------------


class TestTeamAddPanel:
    async def test_add_returns_panel_fragment(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_PANEL},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "team-panel")

    async def test_duplicate_returns_panel_with_error(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r1 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_PANEL},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            cookie = cookie_from_headers(r1.headers) or cookie
            csrf2 = await fresh_csrf(client, cookie)
            r2 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_PANEL},
                data={"_csrf_token": csrf2, "pokemon_id": "25"},
            )
            assert_is_fragment(r2)
            assert "already" in r2.text.lower()


# ---------------------------------------------------------------------------
# htmx POST targeting party-toast — Alpine toast snippet
# ---------------------------------------------------------------------------


class TestTeamAddToast:
    async def test_toast_success(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "demo-party-toast--success")
            assert "pikachu" in r.text.lower()

    async def test_toast_duplicate(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r1 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            cookie = cookie_from_headers(r1.headers) or cookie
            csrf2 = await fresh_csrf(client, cookie)
            r2 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf2, "pokemon_id": "25"},
            )
            assert_is_fragment(r2)
            assert_fragment_contains(r2, "demo-party-toast--warning")
            assert "already" in r2.text.lower()

    async def test_toast_invalid_id(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf, "pokemon_id": "nope"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "demo-party-toast--error")

    async def test_toast_not_found(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf, "pokemon_id": "99999"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "demo-party-toast--error")

    async def test_toast_party_full(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            for pid in (1, 2, 3, 4, 5, 6):
                r = await client.post(
                    "/team/add",
                    headers={"Cookie": cookie, **_HX_TOAST},
                    data={"_csrf_token": csrf, "pokemon_id": str(pid)},
                )
                cookie = cookie_from_headers(r.headers) or cookie
                csrf = await fresh_csrf(client, cookie)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf, "pokemon_id": "7"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "demo-party-toast--warning")
            assert "full" in r.text.lower()

    async def test_toast_contains_alpine_directives(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_TOAST},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "x-data")
            assert_fragment_contains(r, "x-show")
            assert_fragment_contains(r, "x-transition")


# ---------------------------------------------------------------------------
# Remove and reorder
# ---------------------------------------------------------------------------


class TestTeamRemove:
    async def test_remove_slot(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r1 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_PANEL},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            cookie = cookie_from_headers(r1.headers) or cookie
            assert "pikachu" in r1.text.lower()
            csrf2 = await fresh_csrf(client, cookie)
            r = await client.post(
                "/team/remove",
                headers={"Cookie": cookie, "HX-Request": "true"},
                data={"_csrf_token": csrf2, "slot": "0"},
            )
            assert_is_fragment(r)
            assert "pikachu" not in r.text.lower()


class TestTeamReorder:
    async def test_reorder_swaps_slots(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r1 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_PANEL},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            cookie = cookie_from_headers(r1.headers) or cookie
            csrf2 = await fresh_csrf(client, cookie)
            r2 = await client.post(
                "/team/add",
                headers={"Cookie": cookie, **_HX_PANEL},
                data={"_csrf_token": csrf2, "pokemon_id": "1"},
            )
            cookie = cookie_from_headers(r2.headers) or cookie
            csrf3 = await fresh_csrf(client, cookie)
            r = await client.post(
                "/team/reorder",
                headers={"Cookie": cookie, "HX-Request": "true"},
                data={"_csrf_token": csrf3, "from_idx": "0", "to_idx": "1"},
            )
            assert_is_fragment(r)
