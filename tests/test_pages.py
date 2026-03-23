"""Pokédex listing and detail page tests."""

from chirp.testing import TestClient


class TestIndex:
    async def test_listing_renders(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/")
            assert r.status == 200
            assert "pokédex" in r.text.lower() or "pokedex" in r.text.lower()

    async def test_pagination_page_2(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?page=2")
            assert r.status == 200
            assert "page=1" in r.text or "page=3" in r.text

    async def test_type_filter_fire(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?type=fire")
            assert r.status == 200
            assert "fire" in r.text.lower()

    async def test_type_filter_multi_or(self, app) -> None:
        """Multiple ``type`` params — OR match (fire or water)."""
        async with TestClient(app) as client:
            r = await client.get("/?type=fire&type=water")
            assert r.status == 200
            assert "type=fire" in r.text and "type=water" in r.text

    async def test_type_filter_empty(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?type=nonexistenttype")
            assert r.status == 200

    async def test_search_pikachu(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?q=pikachu")
            assert r.status == 200
            assert "pikachu" in r.text.lower()

    async def test_search_no_results(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?q=zzzznotapokemon")
            assert r.status == 200

    async def test_page_zero_normalizes(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?page=0")
            assert r.status == 200

    async def test_page_negative_normalizes(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/?page=-5")
            assert r.status == 200


class TestPokemonDetail:
    async def test_pikachu(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/25")
            assert r.status == 200
            assert "pikachu" in r.text.lower()
            assert "HP" in r.text
            assert "ATK" in r.text

    async def test_bulbasaur(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/1")
            assert r.status == 200
            assert "bulbasaur" in r.text.lower()

    async def test_detail_has_navigation(self, app) -> None:
        """Detail page for mid-dex Pokémon should have prev/next links."""
        async with TestClient(app) as client:
            r = await client.get("/pokemon/25")
            assert r.status == 200
            assert "/pokemon/24" in r.text or "/pokemon/26" in r.text

    async def test_not_found(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/99999")
            assert r.status == 404

    async def test_add_to_party_form_present(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/25")
            assert r.status == 200
            assert 'hx-post="/team/add"' in r.text
            assert 'hx-target="#party-toast"' in r.text

    async def test_type_matchups_use_ascii_leds_and_explanatory_tooltips(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/pokemon/1")
            assert r.status == 200
            assert "demo-type-matchup-led" in r.text
            assert "demo-type-matchup-led__cell" in r.text
            assert "chirpui-tooltip" in r.text
            assert "Super-effective" in r.text
            assert "Fire-type" in r.text


class TestMatchupTypeSlug:
    def test_plain_and_multiplier_suffix(self) -> None:
        from chirp_demo_pokedex.pokemon import matchup_type_slug

        assert matchup_type_slug("Grass (0.25x)") == "grass"
        assert matchup_type_slug("Fire (4x)") == "fire"
        assert matchup_type_slug("Water") == "water"
        assert matchup_type_slug("—") == ""
        assert matchup_type_slug("") == ""


class TestMatchupTooltipExplanation:
    def test_weak_resist_immune(self) -> None:
        from chirp_demo_pokedex.pokemon import matchup_tooltip_explanation

        assert "2x" in matchup_tooltip_explanation("Fire", "weak")
        assert "Super-effective" in matchup_tooltip_explanation("Fire", "weak")
        assert "4x" in matchup_tooltip_explanation("Fire (4x)", "weak")
        assert "1/2x" in matchup_tooltip_explanation("Water", "resist")
        assert "1/4x" in matchup_tooltip_explanation("Grass (0.25x)", "resist")
        assert "Immune" in matchup_tooltip_explanation("Ground", "immune")
