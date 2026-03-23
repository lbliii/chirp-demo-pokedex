"""Fragment and dual-path tests — verify htmx vs plain behavior diverges correctly.

Demonstrates:
- ``client.fragment()`` for GET htmx requests
- ``assert_is_fragment`` / ``assert_fragment_contains`` for response verification
- Dual-path: same route returns redirect (plain) vs fragment (htmx)
- Alpine directive presence in fragment markup
"""

from chirp.testing import (
    TestClient,
    assert_fragment_contains,
    assert_fragment_not_contains,
    assert_is_fragment,
)
from helpers import cookie_from_headers, csrf_from_html, session_with_csrf


class TestIndexBoostedNavigation:
    """GET / under hx-boost returns a full page; hx-select extracts #page-content.

    With hx-boost on the shell, GET requests return full pages; boosted nav uses
    hx-select="#page-content" so swaps replace the inner region only (no nested <main>).
    These tests verify the response is valid for both plain and boosted GET.
    """

    async def test_plain_get_returns_full_page(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/")
            assert r.status == 200
            assert "<html" in r.text.lower()
            assert 'id="main"' in r.text
            assert 'id="page-content"' in r.text
            assert r.text.count('id="main"') == 1

    async def test_boosted_get_returns_full_page_with_main(self, app) -> None:
        """hx-boost GETs still return full page — client extracts #page-content."""
        async with TestClient(app) as client:
            r = await client.fragment("/", target="main")
            assert r.status == 200
            assert 'id="main"' in r.text
            assert 'id="page-content"' in r.text

    async def test_boosted_search_includes_results(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.fragment("/?q=pikachu", target="main")
            assert r.status == 200
            assert "pikachu" in r.text.lower()

    async def test_boosted_type_filter_includes_type(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.fragment("/?type=fire", target="main")
            assert r.status == 200
            assert "fire" in r.text.lower()


class TestDetailBoostedNavigation:
    """GET /pokemon/<id> under hx-boost returns full page with detail content."""

    async def test_plain_detail_full_page(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/25")
            assert r.status == 200
            assert "<html" in r.text.lower()
            assert "pikachu" in r.text.lower()

    async def test_boosted_detail_has_content(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.fragment("/pokemon/25", target="main")
            assert r.status == 200
            assert "pikachu" in r.text.lower()

    async def test_detail_has_add_form(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/25")
            assert r.status == 200
            assert 'hx-post="/team/add"' in r.text
            assert 'hx-target="#party-toast"' in r.text


class TestTeamDualPath:
    """POST /team/add returns redirect (plain) vs fragment (htmx)."""

    async def test_plain_post_redirects(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={"Cookie": cookie},
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert r.status in (302, 303), f"Expected redirect, got {r.status}"
            loc = dict(r.headers).get("location", "")
            assert loc, "Missing Location header on redirect"

    async def test_htmx_post_returns_fragment(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={
                    "Cookie": cookie,
                    "HX-Request": "true",
                    "HX-Target": "party-toast",
                },
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "demo-party-toast")

    async def test_htmx_panel_target_returns_panel(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={
                    "Cookie": cookie,
                    "HX-Request": "true",
                    "HX-Target": "team-panel",
                },
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "team-panel")
            assert_fragment_not_contains(r, "<html")


class TestToastAlpineContract:
    """Party toast fragments must include Alpine directives for auto-dismiss."""

    async def test_success_toast_has_alpine(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={
                    "Cookie": cookie,
                    "HX-Request": "true",
                    "HX-Target": "party-toast",
                },
                data={"_csrf_token": csrf, "pokemon_id": "25"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "x-data")
            assert_fragment_contains(r, "x-show")
            assert_fragment_contains(r, "x-transition")

    async def test_error_toast_has_alpine(self, app) -> None:
        async with TestClient(app) as client:
            cookie, csrf = await session_with_csrf(client)
            r = await client.post(
                "/team/add",
                headers={
                    "Cookie": cookie,
                    "HX-Request": "true",
                    "HX-Target": "party-toast",
                },
                data={"_csrf_token": csrf, "pokemon_id": "99999"},
            )
            assert_is_fragment(r)
            assert_fragment_contains(r, "x-data")
            assert_fragment_contains(r, "x-show")


class TestTeamPageFragments:
    """Team page fragments include required HTMX disinherit attributes."""

    async def test_team_page_has_fragment_island(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/team")
            assert r.status == 200
            assert 'id="team-panel"' in r.text
            assert "chirpui-fragment-island" in r.text

    async def test_team_panel_has_disinherit(self, app) -> None:
        """The team-panel div must disinherit hx-select/target to isolate swaps."""
        async with TestClient(app) as client:
            r = await client.get("/team")
            assert r.status == 200
            assert 'hx-disinherit="hx-select hx-target hx-swap"' in r.text


class TestChatPageFragments:
    """Chat page includes SSE connection attributes and disinherit boundaries."""

    async def test_chat_has_sse_connect(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokechat")
            assert r.status == 200
            assert "sse-connect" in r.text
            assert 'hx-ext="sse"' in r.text

    async def test_chat_has_disinherit(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokechat")
            assert r.status == 200
            assert 'hx-disinherit="hx-target hx-swap"' in r.text

    async def test_chat_composer_has_csrf(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokechat")
            assert r.status == 200
            assert "_csrf_token" in r.text

    async def test_chat_composer_has_fragment_safe_attrs(self, app) -> None:
        """Composer form overrides inherited hx-select and suppresses VT flash."""
        async with TestClient(app) as client:
            r = await client.get("/pokechat")
            assert r.status == 200
            assert 'hx-select="unset"' in r.text
            assert "transition:false" in r.text
            assert 'hx-swap="innerHTML transition:false"' in r.text

    async def test_chat_fragment_post_returns_composer(self, app) -> None:
        """POST to /pokechat/message returns a composer fragment, not a redirect."""
        async with TestClient(app) as client:
            page = await client.get("/pokechat")
            cookie = cookie_from_headers(page.headers)
            assert cookie is not None
            csrf = csrf_from_html(page.text)
            r = await client.post(
                "/pokechat/message",
                headers={"Cookie": cookie, "HX-Request": "true"},
                data={
                    "_csrf_token": csrf,
                    "nick": "tester",
                    "message": "hello world",
                },
            )
            assert r.status == 200
            assert "message" in r.text.lower() or "input" in r.text.lower()
            assert 'name="message"' in r.text

    async def test_chat_page_has_fill_marker(self, app) -> None:
        """Chat page must include chirpui-page-fill for fill-mode sync."""
        async with TestClient(app) as client:
            r = await client.get("/pokechat")
            assert r.status == 200
            assert "chirpui-page-fill" in r.text
