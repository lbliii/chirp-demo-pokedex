"""Chirp demo application — Pokédex, team, Pokechat, Professor."""

from __future__ import annotations

import contextvars
import os
from pathlib import Path

import chirp_ui
import httpx
from chirp import (
    App,
    AppConfig,
    EventStream,
    Fragment,
    Redirect,
    Request,
    ShellAction,
    ShellActions,
    ShellActionZone,
    SSEEvent,
    Template,
    get_user,
    is_safe_url,
    login,
    logout,
)
from chirp.data import Query
from chirp.ext.chirp_ui import use_chirp_ui
from chirp.http.request import Request as RequestType
from chirp.http.response import Response, hx_redirect
from chirp.markdown import register_markdown_filter
from chirp.middleware.auth import AuthConfig, AuthMiddleware
from chirp.middleware.builtin import CORSConfig, CORSMiddleware
from chirp.middleware.csrf import CSRFConfig, CSRFMiddleware
from chirp.middleware.protocol import Next
from chirp.middleware.sessions import SessionConfig, SessionMiddleware, get_session
from chirp.middleware.static import StaticFiles
from chirp.pages.shell_actions import shell_actions_fragment
from chirp.security.passwords import verify_password
from chirp.templating.returns import OOB

from chirp_demo_pokedex import chat as chat_mod
from chirp_demo_pokedex import professor as prof_mod
from chirp_demo_pokedex import quiz as quiz_mod
from chirp_demo_pokedex import users as account
from chirp_demo_pokedex.professor import PROFESSOR_PENDING
from chirp_demo_pokedex.quiz import (
    QUIZ_ANSWER_ID,
    QUIZ_CHOICES,
    QUIZ_LAST_CORRECT,
    QUIZ_LOCKED,
    QUIZ_POINTS_EARNED,
    QUIZ_ROUND,
    QUIZ_SCORE,
    QUIZ_STREAK,
)
from chirp_demo_pokedex.users import TEAM_KEY
from chirp_demo_pokedex.pokemon import (
    TYPE_COLORS,
    Pokemon,
    cache_all_types,
    capture_rate_percent,
    flavor_display,
    format_height_dm,
    format_weight_hg,
    gender_donut,
    get_all_types,
    growth_rate_title,
    index_path,
    index_search_htmx_url,
    matchup_tooltip_explanation,
    matchup_type_slug,
    normalize_type_filters,
    pagination_url_pattern,
    parse_abilities,
    parse_evolution_chain,
    pokemon_to_dict,
    query_pokemon,
    toggle_type_selection,
    type_effectiveness,
)

PACKAGE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
MIGRATIONS_DIR = PACKAGE_DIR / "migrations"
STATIC_DIR = PACKAGE_DIR / "static"

# Clears Pokémon detail shell controls on boosted navigation to non-detail routes.
_CLEAR_SHELL_ACTIONS = ShellActions()


_ollama_client: contextvars.ContextVar[httpx.AsyncClient | None] = contextvars.ContextVar(
    "ollama_client",
    default=None,
)


def _sqlite_url() -> str:
    raw = os.environ.get("SQLITE_PATH", str(PACKAGE_DIR / "pokedex.db"))
    path = Path(raw).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


def _api_key() -> str:
    env = os.environ.get("CHIRP_ENV", "development").lower()
    key = (os.environ.get("API_KEY") or "").strip()
    if env == "production" and not key:
        msg = "API_KEY is required when CHIRP_ENV=production"
        raise ValueError(msg)
    return key or "demo-key-change-me"


def _debug() -> bool:
    return os.environ.get("DEBUG", "true").lower() in ("1", "true", "yes")


class APIKeyMiddleware:
    """Bearer token auth for /api/ (except health)."""

    __slots__ = ("_exclude", "_key", "_protect")

    def __init__(
        self,
        key: str,
        protect: str = "/api/",
        exclude: tuple[str, ...] = (),
    ) -> None:
        self._key = key
        self._protect = protect
        self._exclude = exclude

    async def __call__(self, request: RequestType, next: Next) -> Response:
        if not request.path.startswith(self._protect):
            return await next(request)
        if request.path in self._exclude:
            return await next(request)
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return Response(
                body='{"error": "Missing API key", "status": 401}',
                status=401,
                content_type="application/json",
            )
        token = auth[7:]
        if token != self._key:
            return Response(
                body='{"error": "Invalid API key", "status": 401}',
                status=401,
                content_type="application/json",
            )
        return await next(request)


def _is_htmx(request: RequestType) -> bool:
    return request.headers.get("HX-Request", "").lower() == "true"


def _is_toast_target(request: RequestType) -> bool:
    return request.headers.get("HX-Target", "") == "party-toast"


def _party_type_shell_style(types_list: list[str]) -> str:
    """CSS variables for dual-type gradient on the Add-to-party shell button."""
    clean = [t.strip().lower() for t in types_list if t.strip()]
    t1 = TYPE_COLORS.get(clean[0], "#6b7280") if clean else "#6b7280"
    t2 = TYPE_COLORS.get(clean[1], t1) if len(clean) >= 2 else t1
    return f"--demo-party-t1: {t1}; --demo-party-t2: {t2};"


def _template_with_shell_oob(
    request: RequestType,
    *,
    shell_actions: ShellActions,
    template_name: str,
    **context: object,
) -> OOB | Template:
    """Append shell-actions OOB on boosted fragment nav so #chirp-shell-actions stays in sync.

    Pass empty ``ShellActions()`` (e.g. ``_CLEAR_SHELL_ACTIONS``) to clear detail-only controls.
    """
    page = Template(template_name, shell_actions=shell_actions, **context)
    if not request.is_fragment or not request.is_boosted or request.is_history_restore:
        return page
    frag_meta = shell_actions_fragment(shell_actions)
    if frag_meta is None:
        return page
    tmpl_name, block_name, target = frag_meta
    return OOB(
        page,
        Fragment(
            tmpl_name,
            block_name,
            target=target,
            swap="innerHTML",
            shell_actions=shell_actions,
        ),
    )


def _party_toast(message: str, variant: str = "success") -> Response:
    """Return a small Alpine-driven toast snippet for htmx swap."""
    html = (
        f'<div x-data="{{ show: true }}" x-show="show" x-transition x-cloak'
        f' x-init="setTimeout(() => show = false, 3000)"'
        f' class="demo-party-toast demo-party-toast--{variant}">'
        f"{message}</div>"
    )
    return Response(body=html).with_status(200).with_header("Content-Type", "text/html")


def _get_party() -> list[int | None]:
    try:
        sess = get_session()
    except LookupError:
        return [None] * 6
    return account.normalize_party(sess.get(TEAM_KEY))


def _set_party(party: list[int | None]) -> None:
    sess = get_session()
    sess[TEAM_KEY] = list(party[:6]) + [None] * max(0, 6 - len(party))


async def _persist_party(app: App, party: list[int | None]) -> None:
    _set_party(party)
    u = get_user()
    if u.is_authenticated:
        await account.save_roster_party(app.db, int(u.id), party)


async def _hydrate_party_from_db_if_empty(app: App) -> None:
    u = get_user()
    if not u.is_authenticated:
        return
    party = _get_party()
    if any(x is not None for x in party):
        return
    db_party = await account.load_roster_party(app.db, int(u.id))
    if db_party and any(x is not None for x in db_party):
        _set_party(db_party)


async def _merge_roster_on_auth(app: App, user: account.AppUser, guest_party: object) -> None:
    guest_norm = account.normalize_party(guest_party) if isinstance(guest_party, list) else [None] * 6
    db_party = await account.load_roster_party(app.db, int(user.id))
    if db_party is not None and any(x is not None for x in db_party):
        _set_party(db_party)
    elif any(x is not None for x in guest_norm):
        _set_party(guest_norm)
        await account.save_roster_party(app.db, int(user.id), guest_norm)
    else:
        _set_party([None] * 6)


def create_app() -> App:
    _api_key()  # validate env early
    config = AppConfig(
        template_dir=str(TEMPLATES_DIR),
        debug=_debug(),
        worker_mode="async",
        view_transitions=True,
    )
    app = App(
        config=config,
        db=_sqlite_url(),
        migrations=str(MIGRATIONS_DIR),
    )
    register_markdown_filter(app)
    use_chirp_ui(app, strict=False)
    chirp_ui.register_colors(TYPE_COLORS)

    app.add_middleware(StaticFiles(directory=str(STATIC_DIR), prefix="/demo-static"))

    secret = os.environ.get("SESSION_SECRET", "dev-only-change-me-in-production")
    app.add_middleware(
        SessionMiddleware(
            SessionConfig(secret_key=secret, cookie_name="chirp_session_pokedex_demo"),
        )
    )

    async def load_user(user_id: str) -> account.AppUser | None:
        return await account.fetch_user_by_id(app.db, user_id)

    app.add_middleware(AuthMiddleware(AuthConfig(load_user=load_user)))

    app.add_middleware(CSRFMiddleware(CSRFConfig()))

    app.add_middleware(
        CORSMiddleware(
            CORSConfig(
                allow_origins=("*",),
                allow_methods=("GET", "HEAD", "OPTIONS"),
                allow_headers=("Authorization", "Content-Type"),
            )
        )
    )
    app.add_middleware(
        APIKeyMiddleware(
            key=_api_key(),
            protect="/api/",
            exclude=("/api/health",),
        )
    )

    @app.on_worker_startup
    async def _startup_cache() -> None:
        await cache_all_types(app.db)

    @app.on_worker_startup
    async def _startup_ollama() -> None:
        base = prof_mod.OLLAMA_BASE.rstrip("/")
        client = httpx.AsyncClient(base_url=base, timeout=120.0)
        _ollama_client.set(client)

    @app.on_worker_shutdown
    async def _shutdown_ollama() -> None:
        c = _ollama_client.get()
        if c:
            await c.aclose()
            _ollama_client.set(None)

    def _ollama() -> httpx.AsyncClient:
        c = _ollama_client.get()
        if c is None:
            c = httpx.AsyncClient(base_url=prof_mod.OLLAMA_BASE.rstrip("/"), timeout=120.0)
            _ollama_client.set(c)
        return c

    @app.template_filter("type_color")
    def type_color(type_name: str) -> str:
        return TYPE_COLORS.get(type_name.lower(), "#777")

    @app.template_filter("matchup_type_slug")
    def matchup_type_slug_filter(label: str) -> str:
        return matchup_type_slug(label)

    @app.template_filter("matchup_tooltip")
    def matchup_tooltip_filter(label: str, kind: str = "weak") -> str:
        return matchup_tooltip_explanation(label, kind)

    @app.template_filter("sprite")
    def sprite_url(pokemon_id: int, variant: str = "default") -> str:
        base = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"
        if variant == "artwork":
            return f"{base}/other/official-artwork/{pokemon_id}.png"
        return f"{base}/{pokemon_id}.png"

    @app.template_filter("sprite_art")
    def sprite_art_url(pokemon_id: int) -> str:
        base = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"
        return f"{base}/other/official-artwork/{pokemon_id}.png"

    @app.template_filter("stat_bar")
    def stat_bar(val: int, max_val: int = 255) -> str:
        cap = max(max_val, 1)
        n = max(0, min(15, int(val * 15 / cap)))
        return "█" * n + "░" * (15 - n)

    TYPE_EFFECTS: dict[str, str] = {
        "fire": "meteor",
        "water": "particle_bg",
        "grass": "holy_light",
        "electric": "symbol_rain",
        "psychic": "aurora",
        "ghost": "aurora",
        "dragon": "rune_field",
        "ice": "constellation",
        "fairy": "holy_light",
        "dark": "symbol_rain",
        "steel": "constellation",
        "rock": "meteor",
        "ground": "meteor",
        "flying": "constellation",
        "poison": "aurora",
        "fighting": "meteor",
        "bug": "particle_bg",
        "normal": "constellation",
    }

    @app.template_filter("type_effect")
    def type_effect(type_name: str) -> str:
        return TYPE_EFFECTS.get(type_name.lower(), "constellation")

    @app.template_filter("stat_tier")
    def stat_tier(val: int) -> str:
        if val >= 131:
            return "V.High"
        if val >= 101:
            return "High"
        if val >= 81:
            return "Mid"
        if val >= 51:
            return "Low"
        return "V.Low"

    @app.template_filter("fader_segments")
    def fader_segments(val: int, total: int = 8) -> list[bool]:
        filled = max(0, min(total, round(val * total / 255)))
        return [False] * (total - filled) + [True] * filled

    @app.template_filter("vu_cells")
    def vu_cells(val: int, width: int = 20) -> list[dict[str, object]]:
        filled = max(0, min(width, round(val * width / 255)))
        hot_start = int(width * 0.75)
        cells: list[dict[str, object]] = []
        for i in range(width):
            is_filled = i < filled
            is_hot = is_filled and i >= hot_start
            is_peak = is_hot and i == filled - 1
            cells.append({"filled": is_filled, "hot": is_hot, "peak": is_peak})
        return cells

    @app.template_filter("stat_fader_variant")
    def stat_fader_variant(val: int) -> str:
        if val >= 100:
            return "success"
        if val >= 50:
            return "accent"
        return "warning"

    @app.template_filter("zpad")
    def zpad(val: int, width: int = 3) -> str:
        return str(val).zfill(width)

    @app.template_filter("chat_time")
    def chat_time(created_ms: int) -> str:
        from datetime import UTC, datetime

        return datetime.fromtimestamp(created_ms / 1000.0, tz=UTC).strftime("%H:%M")

    @app.error(404)
    def not_found(_request: Request) -> dict:
        return {"error": "Not found", "status": 404}

    @app.error(500)
    def internal_error(_request: Request, _exc: Exception) -> dict:
        return {"error": "Internal server error", "status": 500}

    async def _team_slots() -> list[dict[str, object]]:
        await _hydrate_party_from_db_if_empty(app)
        party = _get_party()
        ids = [pid for pid in party if pid is not None]
        if ids:
            placeholders = ", ".join("?" for _ in ids)
            rows = await app.db.fetch(
                Pokemon,
                f"SELECT * FROM pokemon WHERE id IN ({placeholders})",
                *ids,
            )
            by_id = {p.id: p for p in rows}
        else:
            by_id = {}
        slots: list[dict[str, object]] = []
        for pid in party:
            p = by_id.get(pid) if pid is not None else None
            if p is None:
                slots.append({"empty": True})
            else:
                slots.append({"empty": False, "pokemon": p})
        return slots

    async def _team_panel_fragment(error: str = "") -> Fragment:
        slots = await _team_slots()
        filled = sum(1 for s in slots if not s.get("empty"))
        return Fragment(
            "team.html",
            "team_panel",
            slots=slots,
            error=error,
            prefill="",
            filled=filled,
        )

    @app.route("/")
    async def index(request: Request) -> OOB | Template:
        page = max(request.query.get_int("page", default=1) or 1, 1)
        type_filters = normalize_type_filters(request.query.get_list("type"))
        search = (request.query.get("q") or "").strip().lower()
        results, total, total_pages = await query_pokemon(
            app.db,
            page=page,
            per_page=12,
            type_filters=type_filters,
            search=search,
        )
        all_types = await get_all_types(app.db)
        index_href_all = index_path(types=[], q=search)
        tfset = set(type_filters)
        type_href_map = {
            t: index_path(types=toggle_type_selection(type_filters, t), q=search) for t in all_types
        }
        type_filter_active = {t: (t.strip().lower() in tfset) for t in all_types}
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="index.html",
            pokemon=results,
            all_types=all_types,
            selected_types=type_filters,
            type_href_map=type_href_map,
            type_filter_active=type_filter_active,
            index_href_all=index_href_all,
            search_htmx_url=index_search_htmx_url(type_filters),
            pagination_url_pattern=pagination_url_pattern(types=type_filters, q=search),
            search=search,
            page=page,
            total=total,
            total_pages=total_pages,
        )

    @app.route("/pokemon/{pokemon_id}")
    async def pokemon_detail(pokemon_id: int, _request: Request) -> OOB | Template | tuple:
        pokemon = await Query(Pokemon, "pokemon").where("id = ?", pokemon_id).fetch_one(app.db)
        if pokemon is None:
            return ({"error": "Pokemon not found", "status": 404}, 404)
        prev_id = await app.db.fetch_val(
            "SELECT id FROM pokemon WHERE id < ? ORDER BY id DESC LIMIT 1",
            pokemon_id,
        )
        next_id = await app.db.fetch_val(
            "SELECT id FROM pokemon WHERE id > ? ORDER BY id ASC LIMIT 1",
            pokemon_id,
        )
        stats = [
            ("HP", pokemon.hp),
            ("ATK", pokemon.attack),
            ("DEF", pokemon.defense),
            ("SpA", pokemon.sp_attack),
            ("SpD", pokemon.sp_defense),
            ("SPD", pokemon.speed),
        ]
        total_bst = sum(v for _, v in stats)
        best_stat = max(stats, key=lambda s: s[1])
        worst_stat = min(stats, key=lambda s: s[1])
        types_list = [t.strip() for t in pokemon.types.split(",") if t.strip()]
        matchups = type_effectiveness(types_list)
        abilities = parse_abilities(pokemon.abilities)
        raw_evo = parse_evolution_chain(pokemon.evolution_chain)
        evolution_display: list[dict[str, object]] = []
        for e in raw_evo:
            slug = str(e.get("name", ""))
            evolution_display.append(
                {
                    "id": int(e["id"]),
                    "label": slug.replace("-", " ").title(),
                    "trigger": e.get("trigger"),
                }
            )
        evo_step = next(
            (i for i, row in enumerate(evolution_display) if row["id"] == pokemon.id),
            0,
        )
        flavor = flavor_display(pokemon.flavor_text)
        female_pct, gender_label = gender_donut(pokemon.gender_rate)
        gr = pokemon.gender_rate
        show_gender_donut = gr is not None and gr >= 0
        genderless_flag = gr is not None and gr < 0
        catch_pct = capture_rate_percent(pokemon.capture_rate)
        egg_labels = [
            g.strip().replace("-", " ").title()
            for g in (pokemon.egg_groups or "").split(",")
            if g.strip()
        ]
        hatch_steps = (pokemon.hatch_counter or 0) * 256
        height_label = format_height_dm(pokemon.height)
        weight_label = format_weight_hg(pokemon.weight)
        bexp = str(pokemon.base_experience) if pokemon.base_experience is not None else "—"
        happy = str(pokemon.base_happiness) if pokemon.base_happiness is not None else "—"
        biology_items = [
            {"term": "Height", "detail": height_label},
            {"term": "Weight", "detail": weight_label},
            {
                "term": "Habitat",
                "detail": pokemon.habitat.replace("-", " ").title() if pokemon.habitat else "—",
            },
            {
                "term": "Shape",
                "detail": pokemon.shape.replace("-", " ").title() if pokemon.shape else "—",
            },
            {
                "term": "Color",
                "detail": pokemon.color.replace("-", " ").title() if pokemon.color else "—",
            },
            {"term": "Base Experience", "detail": bexp},
        ]
        evo_labels = [str(e["label"]) for e in evolution_display]
        add_party_label = f"Add {pokemon.name} to party"
        party_style = _party_type_shell_style(types_list)
        shell_actions = ShellActions(
            primary=ShellActionZone(
                items=(
                    ShellAction(
                        id="pokemon-add-party",
                        kind="form",
                        label=add_party_label,
                        variant="primary",
                        form_action="/team/add",
                        hidden_fields=(("pokemon_id", str(pokemon.id)),),
                        hx_post="/team/add",
                        hx_target="#party-toast",
                        hx_swap="innerHTML",
                        hx_disinherit="hx-select",
                        submit_surface="pulsing" if pokemon.legendary else "shimmer",
                        attrs=f'style="{party_style}"',
                    ),
                ),
            ),
            controls=ShellActionZone(
                items=(
                    ShellAction(
                        id="pokemon-team-prefill",
                        kind="link",
                        label="Team builder",
                        href=f"/team?prefill={pokemon.id}#party-add",
                        variant="ghost",
                        size="sm",
                        attrs=(
                            ' hx-boost="true" hx-target="#page-content" '
                            'hx-swap="innerHTML" hx-select="#page-content"'
                        ),
                    ),
                ),
            ),
        )
        return _template_with_shell_oob(
            _request,
            shell_actions=shell_actions,
            template_name="pokemon_detail.html",
            detail=pokemon,
            prev_id=prev_id,
            next_id=next_id,
            stats=stats,
            total_bst=total_bst,
            best_stat=best_stat,
            worst_stat=worst_stat,
            matchups=matchups,
            abilities=abilities,
            evolution_display=evolution_display,
            evo_labels=evo_labels,
            evo_step=evo_step,
            flavor=flavor,
            female_pct=female_pct,
            gender_label=gender_label,
            catch_pct=catch_pct,
            egg_labels=egg_labels,
            hatch_steps=hatch_steps,
            height_label=height_label,
            weight_label=weight_label,
            growth_label=growth_rate_title(pokemon.growth_rate),
            biology_items=biology_items,
            happy_label=happy,
            show_gender_donut=show_gender_donut,
            genderless_flag=genderless_flag,
        )

    @app.route("/team")
    async def team_page(request: Request) -> OOB | Template:
        slots = await _team_slots()
        notice = (request.query.get("notice") or "").strip().lower()
        prefill = (request.query.get("prefill") or "").strip()
        if not prefill.isdigit():
            prefill = ""
        filled = sum(1 for s in slots if not s.get("empty"))
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="team.html",
            slots=slots,
            notice=notice,
            prefill=prefill,
            filled=filled,
            error="",
        )

    @app.route("/team/add", methods=["POST"])
    async def team_add(request: Request) -> Fragment | Response:
        form = await request.form()
        raw = (form.get("pokemon_id") or "").strip()
        toast = _is_toast_target(request)

        if not raw.isdigit():
            if toast:
                return _party_toast("Invalid Dex number.", variant="error")
            if not _is_htmx(request):
                return hx_redirect("/team?notice=invalid")
            return await _team_panel_fragment("Enter a valid National Dex number (1-1025).")

        pid = int(raw)
        exists = await Query(Pokemon, "pokemon").where("id = ?", pid).fetch_one(app.db)
        if exists is None:
            if toast:
                return _party_toast(f"No Pokémon #{pid} found.", variant="error")
            if not _is_htmx(request):
                return hx_redirect("/team?notice=notfound")
            return await _team_panel_fragment(f"No Pokémon with id #{pid} in this Pokédex.")

        party = _get_party()
        if pid in party:
            if toast:
                msg = f"{exists.name.capitalize()} is already in your party."
                return _party_toast(msg, variant="warning")
            if not _is_htmx(request):
                return hx_redirect("/team?notice=duplicate")
            return await _team_panel_fragment("That Pokémon is already in your party.")

        placed = False
        for i in range(6):
            if party[i] is None:
                party[i] = pid
                placed = True
                break
        if not placed:
            if toast:
                return _party_toast("Party full! Remove someone first.", variant="warning")
            if not _is_htmx(request):
                return hx_redirect("/team?notice=full")
            return await _team_panel_fragment("Party is full (6). Remove a Pokémon to add another.")

        await _persist_party(app, party)
        if toast:
            return _party_toast(f"{exists.name.capitalize()} added to your party!")
        if not _is_htmx(request):
            return hx_redirect("/team?notice=added")
        return await _team_panel_fragment()

    @app.route("/team/remove", methods=["POST"])
    async def team_remove(request: Request) -> Fragment:
        form = await request.form()
        slot_s = (form.get("slot") or "").strip()
        if not slot_s.isdigit():
            return await _team_panel_fragment()
        slot = int(slot_s)
        party = _get_party()
        if 0 <= slot < 6:
            party[slot] = None
        await _persist_party(app, party)
        return await _team_panel_fragment()

    @app.route("/team/reorder", methods=["POST"])
    async def team_reorder(request: Request) -> Fragment:
        form = await request.form()
        from_idx = int(form.get("from_idx") or "-1")
        to_idx = int(form.get("to_idx") or "-1")
        party = _get_party()
        if 0 <= from_idx < 6 and 0 <= to_idx < 6 and from_idx != to_idx:
            a = party[from_idx]
            b = party[to_idx]
            party[from_idx] = b
            party[to_idx] = a
            await _persist_party(app, party)
        return await _team_panel_fragment()

    @app.route("/team/view/{trainer_name}")
    async def team_public_view(trainer_name: str, request: Request) -> OOB | Template | tuple:
        trainer = await account.fetch_user_by_display_name(app.db, trainer_name)
        if trainer is None:
            return ({"error": "Trainer not found", "status": 404}, 404)
        roster = await account.load_roster_party(app.db, trainer.id)
        party = roster if roster else [None] * 6
        ids = [pid for pid in party if pid is not None]
        if ids:
            placeholders = ", ".join("?" for _ in ids)
            rows = await app.db.fetch(
                Pokemon,
                f"SELECT * FROM pokemon WHERE id IN ({placeholders})",
                *ids,
            )
            by_id = {p.id: p for p in rows}
        else:
            by_id = {}
        slots: list[dict[str, object]] = []
        for pid in party:
            p = by_id.get(pid) if pid is not None else None
            if p is None:
                slots.append({"empty": True})
            else:
                slots.append({"empty": False, "pokemon": p})
        filled = sum(1 for s in slots if not s.get("empty"))
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="team.html",
            slots=slots,
            notice="",
            prefill="",
            filled=filled,
            error="",
            view_trainer=trainer.display_name,
        )

    def _require_chat_user() -> tuple[str, int]:
        """Return (nick, user_id) for the authenticated user, or raise Redirect."""
        u = get_user()
        if not u.is_authenticated:
            raise Redirect("/login?next=/pokechat")
        return u.name, int(u.id)

    @app.route("/pokechat")
    async def pokechat_page(request: Request) -> OOB | Template | Redirect:
        u = get_user()
        if not u.is_authenticated:
            return Redirect("/login?next=/pokechat")
        nick = u.name
        rows = await chat_mod.recent_messages(app.db, limit=100)
        users = chat_mod.online_users()
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="chat.html",
            messages=rows,
            nick=nick,
            nick_color=chat_mod.nick_color,
            online_users=users,
            online_count=chat_mod.online_count(),
        )

    @app.route("/pokechat/message", methods=["POST"])
    async def pokechat_post(request: Request) -> Fragment | Redirect:
        u = get_user()
        if not u.is_authenticated:
            return Redirect("/login?next=/pokechat")
        nick = u.name
        uid = int(u.id)
        form = await request.form()
        raw_body = chat_mod.sanitize_body(str(form.get("message") or ""))
        if not raw_body:
            return Fragment("chat.html", "composer_only", nick=nick)
        parsed = chat_mod.parse_slash_command(raw_body)
        row_id = await chat_mod.insert_message(
            app.db,
            nick,
            parsed.body,
            user_id=uid,
        )
        msg = await chat_mod.fetch_message(app.db, row_id)
        if msg:
            if parsed.is_emote:
                await chat_mod.publish_emote(msg)
            else:
                await chat_mod.publish_message(msg)
        return Fragment("chat.html", "composer_only", nick=nick)

    @app.route("/pokechat/stream", referenced=True)
    def pokechat_stream(_request: Request) -> EventStream | Response:
        u = get_user()
        if not u.is_authenticated:
            return Response(body="", status=401)
        nick = u.name

        async def generate() -> object:
            q = await chat_mod.subscribe(nick)
            try:
                while True:
                    payload = await q.get()
                    yield SSEEvent(event=payload.event, data=payload.data)
            finally:
                await chat_mod.unsubscribe(q)

        return EventStream(generate())

    async def _quiz_load_pokemon(pokemon_id: int) -> Pokemon | None:
        return await Query(Pokemon, "pokemon").where("id = ?", pokemon_id).fetch_one(app.db)

    async def _quiz_context(sess: dict[str, object]) -> dict[str, object]:
        aid = int(sess[QUIZ_ANSWER_ID])
        answer_pokemon = await _quiz_load_pokemon(aid)
        if answer_pokemon is None:
            msg = "quiz answer pokemon missing"
            raise RuntimeError(msg)
        score = int(sess.get(QUIZ_SCORE, 0) or 0)
        streak = int(sess.get(QUIZ_STREAK, 0) or 0)
        round_n = max(1, int(sess.get(QUIZ_ROUND, 1) or 1))
        progress_value = min(round_n, 10)
        choices = sess.get(QUIZ_CHOICES) or []
        locked = bool(sess.get(QUIZ_LOCKED))
        phase = "reveal" if locked else "question"
        lb = await quiz_mod.leaderboard(app.db, limit=10)
        preview = lb[:5]
        last_correct = sess.get(QUIZ_LAST_CORRECT)
        if last_correct is not None:
            last_correct = bool(last_correct)
        points_earned = int(sess.get(QUIZ_POINTS_EARNED, 0) or 0)
        return {
            "answer_pokemon": answer_pokemon,
            "choices": choices,
            "score": score,
            "streak": streak,
            "round_n": round_n,
            "progress_value": progress_value,
            "phase": phase,
            "leaderboard_rows": lb,
            "leaderboard_preview": preview,
            "last_correct": last_correct,
            "points_earned": points_earned,
            "leaderboard_only": False,
        }

    async def _quiz_ensure_round() -> None:
        sess = get_session()
        if sess.get(QUIZ_LOCKED):
            return
        if sess.get(QUIZ_CHOICES):
            return
        rnd = await quiz_mod.pick_round(app.db)
        sess[QUIZ_ANSWER_ID] = rnd.answer_id
        sess[QUIZ_CHOICES] = rnd.choices
        # Restore last session score/streak for returning authenticated users.
        u = get_user()
        if u.is_authenticated and QUIZ_SCORE not in sess:
            saved_score, saved_streak = await quiz_mod.restore_session_state(
                app.db, int(u.id)
            )
            sess[QUIZ_SCORE] = saved_score
            sess[QUIZ_STREAK] = saved_streak
        else:
            sess.setdefault(QUIZ_SCORE, 0)
            sess.setdefault(QUIZ_STREAK, 0)
        sess.setdefault(QUIZ_ROUND, 1)

    @app.route("/quiz")
    async def quiz_page(request: Request) -> OOB | Template:
        sess = get_session()
        await _quiz_ensure_round()
        ctx = await _quiz_context(sess)
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="quiz.html",
            **ctx,
        )

    @app.route("/quiz/leaderboard")
    async def quiz_leaderboard_page(request: Request) -> OOB | Template:
        rows = await quiz_mod.leaderboard(app.db, limit=10)
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="quiz.html",
            leaderboard_only=True,
            leaderboard_rows=rows,
        )

    @app.route("/quiz/answer", methods=["POST"])
    async def quiz_answer(_request: Request) -> Fragment:
        form = await _request.form()
        sess = get_session()
        await _quiz_ensure_round()
        choice_raw = (form.get("choice_id") or "").strip()
        if sess.get(QUIZ_LOCKED):
            ctx = await _quiz_context(sess)
            return Fragment("quiz.html", "hx_answer", **ctx)
        if not choice_raw.isdigit():
            ctx = await _quiz_context(sess)
            return Fragment("quiz.html", "hx_next", **ctx)
        choice_id = int(choice_raw)
        answer_id = int(sess[QUIZ_ANSWER_ID])
        correct = quiz_mod.check_answer(answer_id, choice_id)
        streak_before = int(sess.get(QUIZ_STREAK, 0) or 0)
        points = 0
        if correct:
            points = quiz_mod.points_for_correct(streak_before)
            sess[QUIZ_SCORE] = int(sess.get(QUIZ_SCORE, 0) or 0) + points
            sess[QUIZ_STREAK] = streak_before + 1
        else:
            sess[QUIZ_STREAK] = 0
        sess[QUIZ_LOCKED] = True
        sess[QUIZ_LAST_CORRECT] = correct
        sess[QUIZ_POINTS_EARNED] = points
        u = get_user()
        if u.is_authenticated:
            await quiz_mod.update_score(
                app.db,
                int(u.id),
                correct=correct,
                session_score=int(sess.get(QUIZ_SCORE, 0) or 0),
                session_streak=int(sess.get(QUIZ_STREAK, 0) or 0),
            )
        ctx = await _quiz_context(sess)
        return Fragment("quiz.html", "hx_answer", **ctx)

    @app.route("/quiz/next", methods=["POST"])
    async def quiz_next(_request: Request) -> Fragment:
        sess = get_session()
        rnd = await quiz_mod.pick_round(app.db)
        sess[QUIZ_ANSWER_ID] = rnd.answer_id
        sess[QUIZ_CHOICES] = rnd.choices
        sess[QUIZ_LOCKED] = False
        sess[QUIZ_ROUND] = max(1, int(sess.get(QUIZ_ROUND, 1) or 1)) + 1
        sess.pop(QUIZ_LAST_CORRECT, None)
        sess.pop(QUIZ_POINTS_EARNED, None)
        ctx = await _quiz_context(sess)
        return Fragment("quiz.html", "hx_next", **ctx)

    @app.route("/professor")
    async def professor_page(request: Request) -> OOB | Template:
        u = get_user()
        history: list[prof_mod.ProfessorTurn] = []
        if u.is_authenticated:
            history = await prof_mod.recent_professor_turns(app.db, int(u.id), limit=8)
        if not prof_mod.PROFESSOR_ENABLED:
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="professor.html",
                disabled=True,
                ollama_ok=False,
                model=prof_mod.DEFAULT_MODEL,
                answer_markdown="",
                question="",
                token="",
                history=history,
            )
        ok = await prof_mod.ollama_health(_ollama())
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="professor.html",
            disabled=False,
            ollama_ok=ok,
            model=prof_mod.DEFAULT_MODEL,
            answer_markdown="",
            question="",
            token="",
            history=history,
        )

    @app.route("/professor/ask", methods=["POST"])
    async def professor_ask(request: Request) -> Fragment:
        if not prof_mod.PROFESSOR_ENABLED:
            return Fragment(
                "professor.html",
                "answer_area",
                answer_markdown="Professor is disabled.",
            )
        form = await request.form()
        q = (form.get("message") or "").strip()
        if not q:
            return Fragment("professor.html", "answer_area", answer_markdown="")
        if not await prof_mod.ollama_health(_ollama()):
            return Fragment(
                "professor.html",
                "answer_area",
                answer_markdown="**Professor is napping** — Ollama is unreachable. "
                "Start `ollama serve` or check `OLLAMA_BASE`.",
            )
        try:
            sess = get_session()
            sess[PROFESSOR_PENDING] = q
        except LookupError:
            pass
        return Fragment("professor.html", "stream_scaffold", question=q)

    @app.route("/professor/stream", referenced=True)
    def professor_stream() -> EventStream:
        u = get_user()
        try:
            sess = get_session()
            question = sess.pop(PROFESSOR_PENDING, None)
        except LookupError:
            question = None

        async def generate() -> object:
            if not question:
                yield SSEEvent(event="done", data="no question")
                return
            if not await prof_mod.ollama_health(_ollama()):
                yield Fragment(
                    "professor.html",
                    "stream_token",
                    token="Professor is napping — start `ollama serve` or set OLLAMA_BASE.",
                )
                yield SSEEvent(event="done", data="complete")
                return
            prior_msgs: list[dict] = []
            uid: int | None = None
            if u.is_authenticated:
                uid = int(u.id)
                turns = await prof_mod.recent_professor_turns(app.db, uid, limit=8)
                prior_msgs = prof_mod.turns_to_chat_history(turns)
            msgs = await prof_mod.build_professor_messages(
                app.db,
                question,
                prior_messages=prior_msgs,
            )
            answer_parts: list[str] = []
            try:
                async for token in prof_mod.ollama_chat_stream(
                    _ollama(),
                    model=prof_mod.DEFAULT_MODEL,
                    messages=msgs,
                ):
                    answer_parts.append(token)
                    yield Fragment("professor.html", "stream_token", token=token)
            except (httpx.ConnectError, httpx.TimeoutException):
                yield Fragment(
                    "professor.html",
                    "stream_token",
                    token="Could not reach Ollama. Check OLLAMA_BASE.",
                )
            except Exception as exc:
                yield Fragment("professor.html", "stream_token", token=f"Error: {exc}")
            full = "".join(answer_parts)
            if uid is not None and question and full.strip():
                await prof_mod.insert_professor_turn(app.db, uid, question, full)
            yield SSEEvent(event="done", data="complete")

        return EventStream(generate())

    @app.route("/register")
    async def register_get(request: Request) -> OOB | Template:
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="register.html",
            error="",
            username="",
            display_name="",
        )

    @app.route("/register", methods=["POST"])
    async def register_post(request: Request) -> OOB | Template | Redirect:
        form = await request.form()
        username = (form.get("username") or "").strip()
        password = form.get("password") or ""
        password2 = form.get("password_confirm") or ""
        display_name = (form.get("display_name") or "").strip()
        if account.validate_username(username) is None:
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="register.html",
                error="Username must be 3-32 letters, digits, or underscores.",
                username=username,
                display_name=display_name,
            )
        if account.validate_password(password) is None:
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="register.html",
                error="Password must be 8-128 characters.",
                username=username,
                display_name=display_name,
            )
        if password != password2:
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="register.html",
                error="Passwords do not match.",
                username=username,
                display_name=display_name,
            )
        if await account.fetch_user_by_username(app.db, username) is not None:
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="register.html",
                error="That username is already taken.",
                username=username,
                display_name=display_name,
            )
        chosen_display = account.validate_display_name(display_name or username)
        if await account.display_name_taken(app.db, chosen_display):
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="register.html",
                error="That display name is already taken.",
                username=username,
                display_name=display_name,
            )
        try:
            sess = get_session()
            guest_party = sess.get(TEAM_KEY)
        except LookupError:
            guest_party = None
        user = await account.create_user(
            app.db,
            username=username,
            password=password,
            display_name=chosen_display,
        )
        login(user)
        await _merge_roster_on_auth(app, user, guest_party)
        return Redirect("/")

    @app.route("/login")
    async def login_get(request: Request) -> OOB | Template:
        next_url = (request.query.get("next") or "/").strip()
        if not is_safe_url(next_url):
            next_url = "/"
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="login.html",
            error="",
            next_url=next_url,
        )

    @app.route("/login", methods=["POST"])
    async def login_post(request: Request) -> OOB | Template | Redirect:
        form = await request.form()
        username = (form.get("username") or "").strip()
        password = form.get("password") or ""
        next_raw = (form.get("next") or request.query.get("next") or "/").strip()
        row = await account.fetch_user_by_username(app.db, username)
        if row is None or not verify_password(password, row.password_hash):
            nu = next_raw if is_safe_url(next_raw) else "/"
            return _template_with_shell_oob(
                request,
                shell_actions=_CLEAR_SHELL_ACTIONS,
                template_name="login.html",
                error="Invalid username or password.",
                next_url=nu,
            )
        user = account.row_to_user(row)
        try:
            sess = get_session()
            guest_party = sess.get(TEAM_KEY)
        except LookupError:
            guest_party = None
        login(user)
        await _merge_roster_on_auth(app, user, guest_party)
        next_url = next_raw if is_safe_url(next_raw) else "/"
        return Redirect(next_url)

    @app.route("/logout", methods=["POST"])
    async def logout_post(_request: Request) -> Redirect:
        logout()
        return Redirect("/")

    @app.route("/whoami", referenced=True)
    async def whoami(request: Request) -> OOB | Template:
        sha = os.environ.get("GIT_SHA", "local")
        return _template_with_shell_oob(
            request,
            shell_actions=_CLEAR_SHELL_ACTIONS,
            template_name="whoami.html",
            git_sha=sha,
        )

    @app.route("/api/health", referenced=True)
    def health() -> dict:
        return {"status": "ok", "service": "chirp-demo-pokedex"}

    @app.route("/api/pokemon", referenced=True)
    async def api_list_pokemon(request: Request) -> dict:
        page = max(request.query.get_int("page", default=1) or 1, 1)
        per_page = min(max(request.query.get_int("per_page", default=20) or 20, 1), 100)
        type_filters = normalize_type_filters(request.query.get_list("type"))
        search = (request.query.get("q") or "").strip().lower()
        results, total, total_pages = await query_pokemon(
            app.db,
            page=page,
            per_page=per_page,
            type_filters=type_filters,
            search=search,
        )
        return {
            "data": [pokemon_to_dict(p) for p in results],
            "meta": {
                "page": page,
                "per_page": per_page,
                "total": total,
                "pages": total_pages,
            },
        }

    @app.route("/api/pokemon/{pokemon_id}")
    async def api_get_pokemon(pokemon_id: int) -> dict | tuple:
        pokemon = await Query(Pokemon, "pokemon").where("id = ?", pokemon_id).fetch_one(app.db)
        if pokemon is None:
            return ({"error": "Pokemon not found", "status": 404}, 404)
        return {"data": pokemon_to_dict(pokemon)}

    return app


def main() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    application = create_app()
    application.run()
