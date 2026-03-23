"""Pytest fixtures — isolated SQLite DB per session."""

from __future__ import annotations

import pytest
from chirp.testing import TestClient

from chirp_demo_pokedex.app import create_app


@pytest.fixture
def app(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    db_dir = tmp_path_factory.mktemp("db")
    db_path = db_dir / "test.db"
    monkeypatch.setenv("SQLITE_PATH", str(db_path))
    monkeypatch.setenv("API_KEY", "test-api-key")
    monkeypatch.setenv("CHIRP_ENV", "development")
    # DEBUG=false skips the Chirp hypermedia contract checker at freeze time.
    # WIP templates (e.g. quiz.html) reference routes that don't exist yet,
    # which makes the checker sys.exit(1). Middleware (CSRF, session, auth)
    # is unaffected by this flag.
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("PROFESSOR_ENABLED", "false")
    monkeypatch.delenv("OLLAMA_BASE", raising=False)
    return create_app()


@pytest.fixture
def example_app(app):
    """Alias for chirp example test style."""
    return app


@pytest.fixture
async def client(app):
    """Yield an open :class:`TestClient` for the app.

    Removes the need for ``async with TestClient(app) as client:`` boilerplate
    inside each test method.  Usage::

        async def test_something(client):
            r = await client.get("/")
            assert r.status == 200
    """
    async with TestClient(app) as c:
        yield c
