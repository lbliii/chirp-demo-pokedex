"""SSE stream tests — pokechat subscription, presence events, and message delivery.

Uses ``client.sse()`` to open an SSE connection and collect structured events.
When a user subscribes, the chat module broadcasts a "system" (joined) and
a "presence" event to all subscribers, including the new one.
"""

from chirp.testing import TestClient


class TestPokechatSSE:
    async def test_stream_returns_join_events(self, app) -> None:
        """Connecting to the stream produces system + presence events."""
        async with TestClient(app) as client:
            result = await client.sse(
                "/pokechat/stream?nick=testuser",
                max_events=2,
                timeout=3.0,
            )
            assert result.status == 200
            assert len(result.events) >= 2
            event_types = [e.event for e in result.events]
            assert "system" in event_types
            assert "presence" in event_types

    async def test_system_event_contains_nick(self, app) -> None:
        """The system join event includes the subscriber's nick."""
        async with TestClient(app) as client:
            result = await client.sse(
                "/pokechat/stream?nick=pikachu_fan",
                max_events=2,
                timeout=3.0,
            )
            system_events = [e for e in result.events if e.event == "system"]
            assert len(system_events) >= 1
            assert "pikachu_fan" in system_events[0].data

    async def test_presence_event_contains_html(self, app) -> None:
        """The presence event includes rendered user list HTML."""
        async with TestClient(app) as client:
            result = await client.sse(
                "/pokechat/stream?nick=ash",
                max_events=2,
                timeout=3.0,
            )
            presence_events = [e for e in result.events if e.event == "presence"]
            assert len(presence_events) >= 1
            assert "ash" in presence_events[0].data

    async def test_default_nick_when_empty(self, app) -> None:
        """An empty nick query param falls back to a default."""
        async with TestClient(app) as client:
            result = await client.sse(
                "/pokechat/stream?nick=",
                max_events=2,
                timeout=3.0,
            )
            assert result.status == 200
            assert len(result.events) >= 1
