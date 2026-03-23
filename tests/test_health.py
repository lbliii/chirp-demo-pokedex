"""Smoke tests and misc routes."""

from chirp.testing import TestClient


class TestHealth:
    async def test_root_ok(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/")
            assert r.status == 200

    async def test_api_health_no_auth(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/api/health")
            assert r.status == 200
            assert r.json["status"] == "ok"


class TestWhoami:
    async def test_whoami_renders(self, app) -> None:
        async with TestClient(app) as client:
            r = await client.get("/whoami")
            assert r.status == 200

    async def test_whoami_shows_git_sha(self, app, monkeypatch) -> None:
        monkeypatch.setenv("GIT_SHA", "abc123test")
        async with TestClient(app) as client:
            r = await client.get("/whoami")
            assert r.status == 200
            assert "abc123test" in r.text
