"""JSON API smoke tests."""

from chirp.testing import TestClient

_AUTH = {"Authorization": "Bearer test-api-key"}


class TestPokemonApi:
    async def test_list_requires_auth(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/api/pokemon")
            assert r.status == 401

    async def test_list_with_auth(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/api/pokemon", headers=_AUTH)
            assert r.status == 200
            data = r.json
            assert "data" in data
            assert len(data["data"]) >= 1

    async def test_get_pikachu(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/api/pokemon/25", headers=_AUTH)
            assert r.status == 200
            assert r.json["data"]["name"] == "pikachu"
