# chirp-demo-pokedex

Full-stack demo: [bengal-chirp](https://github.com/lbliii/chirp) + [chirp-ui](https://github.com/lbliii/chirp-ui), SQLite (Pokémon data + Pokechat), optional **Professor** (Ollama + retrieval from the same DB), and a six-slot **Team** builder with drag-and-drop reorder (ChirpUI `sortable_list`).

**Disclaimer:** Pokémon names and sprites are third-party; this repo is an educational demo and is not affiliated with Nintendo or The Pokémon Company.

## Features

- **Pokédex** — Paginated catalog and detail pages with ChirpUI shell, type badges, ASCII stat block.
- **Accounts** — Register / log in (`/register`, `/login`) with Argon2 password hashes in SQLite. Logged-in **Team** rosters persist per user; guests stay session-only. **Pokechat** uses your display name when signed in. **Professor** saves Q/A turns per account and feeds recent history into the next Ollama request (still RAG-grounded).
- **Team** — Six slots; add by Dex # or **+ Add to party** button on listing/detail pages. Listing/detail adds use htmx POST → Alpine-driven toast notification (self-dismissing, success/warning/error variants). Team page adds return the full panel fragment. Drag-and-drop reorder via `Alpine.data('teamSortable')` + ChirpUI `sortable_list`. Authenticated users sync to `team_roster`.
- **Pokechat** — Global `#lobby`, messages in SQLite (`user_id` when logged in); live updates via SSE (`/pokechat/stream`).
- **Professor** — Ask questions grounded in SQLite rows (LIKE / token retrieval, no vector DB). Streams tokens over SSE when Ollama is reachable. Degrades gracefully if `OLLAMA_BASE` is down. Saved history for signed-in users.
- **Quiz** — `/quiz` “Who's That Pokémon?” silhouette game: four choices, streak scoring (`10 + streak×5` per correct), HTMX fragments for answer/reveal and “next”, ChirpUI split-flap scoreboard and leaderboard (`/quiz/leaderboard`). Logged-in users persist bests in `quiz_score`.
- **Easter egg** — `GET /whoami` ASCII + optional `GIT_SHA`.

## Requirements

- Python **3.14+**
- [uv](https://docs.astral.sh/uv/) recommended

## Setup

```bash
cd chirp-demo-pokedex
uv sync --extra dev
cp .env.example .env
# Optional: point bengal-chirp at a local checkout — see [tool.uv.sources] in pyproject.toml
uv run python -m chirp_demo_pokedex
```

Open http://127.0.0.1:8000

### Ollama (Professor)

1. Install [Ollama](https://ollama.com/) and run `ollama serve`.
2. Pull a model tag your build supports, e.g. `ollama pull llama3.1:8b` (tags vary).
3. Set `OLLAMA_MODEL` to match. Defaults are in `.env.example`.

In production the web container usually **does not** run Ollama; set `OLLAMA_BASE` to a remote instance or set `PROFESSOR_ENABLED=false`.

### API key

JSON under `/api/` expects `Authorization: Bearer <API_KEY>`, except `GET /api/health`. For production, set `CHIRP_ENV=production` and **require** `API_KEY` (no default).

## ChirpUI icons, navigation & ASCII

- **Sidebar active state** — Sidebar links use ChirpUI's `match=` parameter for automatic path-based highlighting: `sidebar_link("/", "Pokédex", match="exact")` and `sidebar_link("/team", "Team", match="prefix")`. Chirp auto-injects `current_path` into template context — no `nav=` strings needed in route handlers. After htmx navigation, `app_shell_layout.html`'s built-in client-side sync keeps active classes in sync.
- **Icon names** — Sidebar and headers use the `icon` filter with keys from `chirp_ui.icons.ICON_REGISTRY` (e.g. `grid`, `user`, `chat`, `spark`, `add`, `home`, `list`). Unknown names are **passed through unchanged** (so typos show up as literal text, not a crash).
- **Strict warnings** — `use_chirp_ui(app, strict=None)` defaults `strict` to `app.config.debug`. When strict is on, invalid icon names log a **warning** to the `chirp_ui` logger (not a template error). Configure logging if you do not see them in the console.
- **ASCII** — The demo mixes **ChirpUI primitives** (e.g. `ascii_divider` on the Team page) with **custom** monospace blocks in templates (`<pre class="ascii demo-stat-terminal">`, Pokechat MOTD) styled in `static/demo.css`. Full ASCII component set lives under `chirpui/ascii_*.html` in chirp-ui if you want to adopt more.

## Architecture

- **Data** — SQL migrations under `src/chirp_demo_pokedex/migrations/` (Pokémon seed, `chat_message`, `users`, `team_roster`, `professor_turn`, `quiz_score`).
- **Auth** — `SessionMiddleware` + `AuthMiddleware` + `CSRFMiddleware`; passwords via `chirp.security.passwords` (Argon2 with `bengal-chirp[auth]`).
- **UI** — `use_chirp_ui(app)` for filters, static `/static` ChirpUI assets, app shell layout. Type filters on the index use **`filter_chips.html`** (`filter_group` / `filter_chip`), not `filter_bar.html` (that one is the **form + action_strip** toolbar for table-style filters). Pokémon type hex colors are registered once via `chirp_ui.register_colors(TYPE_COLORS)` so templates can pass `color=ty` and `resolve_color` resolves safely.
- **Alpine.js** — `use_chirp_ui(app)` auto-enables Alpine (Chirp is the single authority for injection). Named components register with `Alpine.safeData(name, factory)` — an htmx-safe helper injected by Chirp that works on both full page loads and boosted navigation swaps. Components: `pokechat` (chat slash-commands, scrolling), `teamSortable` (drag-and-drop reorder with `$refs` and `$dispatch`), `professor` (form state, SSE connection indicators), and `quizRound` (answer submit state). Toast notifications on the listing and detail pages use inline `x-data`/`x-show`/`x-transition` for self-dismissing feedback. The hierarchy is: htmx for server round-trips → Alpine for client-side state → vanilla JS only when neither suffices.
- **Theming** — `static/pokedex-theme.css` overrides ChirpUI design tokens (`--chirpui-*`) with a handheld-inspired red/charcoal/cream palette for light, dark, and system theme modes.
- **Chat** — In-process `asyncio.Queue` fan-out to SSE subscribers (single process; scale-out would need DB polling or pub/sub).
- **Professor** — Retrieves candidate rows from SQLite, builds a system prompt + user message, streams Ollama `/api/chat` with `stream: true`.

## Docker

Build and run (mount a volume for SQLite):

```bash
docker build -t chirp-demo-pokedex .
docker run -p 8000:8000 -v pokedex-data:/data -e API_KEY=secret -e SESSION_SECRET=secret chirp-demo-pokedex
```

## Tests / CI

```bash
uv run ruff check .
uv run ruff format --check .
uv run ty check src/
uv run pytest -q
```

## References

- Chirp routing: [filesystem + imperative routes](https://github.com/lbliii/chirp)
- ChirpUI app shell: `chirpui/app_shell_layout.html`
- Sortable pattern: `chirp/examples/chirpui/sortable_reorder/`
