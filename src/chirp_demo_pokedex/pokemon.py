"""Pokémon model, queries, type chart, and JSON helpers."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from urllib.parse import quote_plus

from chirp.data import Query

from chirp_demo_pokedex.typechart_showdown import SHOWDOWN_DAMAGE, TYPE_NAMES_ORDER

SPRITE_BASE = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon"

TYPE_COLORS: dict[str, str] = {
    "normal": "#a8a878",
    "fire": "#f08030",
    "water": "#6890f0",
    "electric": "#f8d030",
    "grass": "#78c850",
    "ice": "#98d8d8",
    "fighting": "#c03028",
    "poison": "#a040a0",
    "ground": "#e0c068",
    "flying": "#a890f0",
    "psychic": "#f85888",
    "bug": "#a8b820",
    "rock": "#b8a038",
    "ghost": "#705898",
    "dragon": "#7038f8",
    "dark": "#705848",
    "steel": "#b8b8d0",
    "fairy": "#ee99ac",
}

_DECODE_MULT: dict[int, float] = {0: 1.0, 1: 2.0, 2: 0.5, 3: 0.0}


def _decode(code: int) -> float:
    return _DECODE_MULT.get(code, 1.0)


def _attack_multiplier(defending_types: list[str], attack: str) -> float:
    m = 1.0
    atk = attack.lower()
    for d in defending_types:
        row = SHOWDOWN_DAMAGE.get(d.lower())
        if row is None:
            continue
        m *= _decode(row.get(atk, 0))
    return m


def _type_title(slug: str) -> str:
    return slug.replace("-", " ").title()


def matchup_type_slug(label: str) -> str:
    """Strip multiplier suffix from matchup labels; return lowercase slug for TYPE_COLORS keys."""
    s = (label or "").strip()
    if not s or s == "—":
        return ""
    base = s.split(" (", 1)[0].strip().lower()
    return base.replace(" ", "-")


def _parse_matchup_display_name(label: str) -> str:
    """Return title-case type name without trailing (Nx) suffix."""
    s = (label or "").strip()
    if "(" in s and s.endswith(")"):
        idx = s.rfind(" (")
        if idx > 0:
            return s[:idx].strip()
    return s


def _parse_matchup_multiplier(label: str) -> float | None:
    """Parse trailing (0.25x) / (4x) from labels; None if absent."""
    s = (label or "").strip()
    if "(" not in s or not s.endswith(")"):
        return None
    idx = s.rfind(" (")
    if idx <= 0:
        return None
    inner = s[idx + 2 : -1].strip().lower().removesuffix("x").strip()
    try:
        return float(inner)
    except ValueError:
        return None


def _format_damage_multiplier_text(m: float) -> str:
    if abs(m - 0.5) < 1e-9:
        return "1/2x"
    if abs(m - 0.25) < 1e-9:
        return "1/4x"
    if abs(m - 0.125) < 1e-9:
        return "1/8x"
    if abs(m - round(m)) < 1e-9:
        r = round(m)
        return f"{r}x"
    return f"{m:g}x"


def matchup_tooltip_explanation(label: str, kind: str) -> str:
    """Human-readable matchup line for tooltip (weak / resist / immune)."""
    k = (kind or "weak").strip().lower()
    name = _parse_matchup_display_name(label)
    if k == "weak":
        m = _parse_matchup_multiplier(label)
        if m is None:
            m = 2.0
        msg = (
            f"Super-effective: {name}-type attacks deal {_format_damage_multiplier_text(m)} damage "
            "to this Pokémon."
        )
        return msg
    if k == "resist":
        m = _parse_matchup_multiplier(label)
        if m is None:
            m = 0.5
        msg = (
            f"Not very effective: {name}-type attacks deal "
            f"{_format_damage_multiplier_text(m)} damage to this Pokémon."
        )
        return msg
    if k == "immune":
        return f"Immune: {name}-type attacks deal no damage."
    return name


def _fmt_weak(label: str, mult: float) -> str:
    if mult <= 2.0 + 1e-9:
        return label
    return f"{label} ({mult:g}x)"


def _fmt_resist(label: str, mult: float) -> str:
    if mult >= 0.5 - 1e-9:
        return label
    return f"{label} ({mult:g}x)"


def type_effectiveness(types: list[str]) -> dict[str, list[str]]:
    """Return matchup labels for incoming attack types (Gen 6+ chart)."""
    tys = [t.strip().lower() for t in types if t.strip()]
    if not tys:
        return {"weak": [], "resist": [], "immune": []}
    weak_rows: list[tuple[float, str]] = []
    resist_rows: list[tuple[float, str]] = []
    immune: list[str] = []
    for atk in TYPE_NAMES_ORDER:
        m = _attack_multiplier(tys, atk)
        label = _type_title(atk)
        if m == 0.0:
            immune.append(label)
        elif m > 1.0:
            weak_rows.append((m, _fmt_weak(label, m)))
        elif m < 1.0:
            resist_rows.append((m, _fmt_resist(label, m)))
    weak_rows.sort(key=lambda x: -x[0])
    resist_rows.sort(key=lambda x: x[0])
    return {
        "weak": [w[1] for w in weak_rows],
        "resist": [r[1] for r in resist_rows],
        "immune": immune,
    }


def format_height_dm(dm: int | None) -> str:
    if dm is None or dm <= 0:
        return "—"
    return f"{dm / 10:.1f} m"


def format_weight_hg(hg: int | None) -> str:
    if hg is None or hg <= 0:
        return "—"
    return f"{hg / 10:.1f} kg"


def format_height_dm_paren(dm: int | None) -> str:
    if dm is None or dm <= 0:
        return ""
    return f"{format_height_dm(dm)} ({dm} dm)"


def format_weight_hg_paren(hg: int | None) -> str:
    if hg is None or hg <= 0:
        return ""
    return f"{format_weight_hg(hg)} ({hg} hg)"


def capture_rate_percent(rate: int | None) -> int:
    if rate is None or rate < 0:
        return 0
    return min(100, max(0, round(rate * 100 / 255)))


def gender_donut(rate: int | None) -> tuple[int, str]:
    """Return (female percent 0-100, label like '87.5% M' or '50% F')."""
    if rate is None or rate < 0:
        return 50, "—"
    if rate == 0:
        return 0, "100% ♂"
    if rate == 8:
        return 100, "100% ♀"
    female_pct = round(rate * 12.5)
    male_pct = 100 - female_pct
    return female_pct, f"{male_pct:g}% ♂"


def growth_rate_title(slug: str | None) -> str:
    if not slug:
        return "—"
    return _type_title(slug)


def parse_abilities(raw: str | None) -> list[tuple[str, bool]]:
    """Return (display name, hidden) from stored `blaze,solar-power*` string."""
    if not raw:
        return []
    out: list[tuple[str, bool]] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        hidden = part.endswith("*")
        slug = part[:-1] if hidden else part
        out.append((_type_title(slug), hidden))
    return out


def parse_evolution_chain(raw: str | None) -> list[dict[str, str | int | None]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [x for x in data if isinstance(x, dict)]


def flavor_display(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(text.replace("\f", " ").replace("\n", " ").split())


@dataclass(frozen=True, slots=True)
class Pokemon:
    id: int
    name: str
    types: str
    hp: int
    attack: int
    defense: int
    sp_attack: int
    sp_defense: int
    speed: int
    generation: int
    legendary: int
    height: int | None = None
    weight: int | None = None
    abilities: str | None = None
    base_experience: int | None = None
    genus: str | None = None
    flavor_text: str | None = None
    capture_rate: int | None = None
    base_happiness: int | None = None
    growth_rate: str | None = None
    habitat: str | None = None
    egg_groups: str | None = None
    gender_rate: int | None = None
    hatch_counter: int | None = None
    color: str | None = None
    shape: str | None = None
    is_mythical: int = 0
    is_baby: int = 0
    evolution_chain: str | None = None


@dataclass(frozen=True, slots=True)
class _TypeRow:
    types: str


ALL_POKEMON = Query(Pokemon, "pokemon").order_by("id")


def pokemon_to_dict(p: Pokemon) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "types": p.types.split(","),
        "hp": p.hp,
        "attack": p.attack,
        "defense": p.defense,
        "sp_attack": p.sp_attack,
        "sp_defense": p.sp_defense,
        "speed": p.speed,
        "generation": p.generation,
        "legendary": bool(p.legendary),
        "sprite": f"{SPRITE_BASE}/{p.id}.png",
        "artwork": f"{SPRITE_BASE}/other/official-artwork/{p.id}.png",
        "height": p.height,
        "weight": p.weight,
        "abilities": p.abilities,
        "base_experience": p.base_experience,
        "genus": p.genus,
        "flavor_text": p.flavor_text,
        "capture_rate": p.capture_rate,
        "base_happiness": p.base_happiness,
        "growth_rate": p.growth_rate,
        "habitat": p.habitat,
        "egg_groups": p.egg_groups.split(",") if p.egg_groups else [],
        "gender_rate": p.gender_rate,
        "hatch_counter": p.hatch_counter,
        "color": p.color,
        "shape": p.shape,
        "is_mythical": bool(p.is_mythical),
        "is_baby": bool(p.is_baby),
        "evolution_chain": parse_evolution_chain(p.evolution_chain),
    }


def normalize_type_filters(raw: list[str]) -> list[str]:
    """Dedupe, lowercase, sort — canonical multi-select type query values."""
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        t = item.strip().lower()
        if not t or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return sorted(out)


def index_query_string(
    *,
    types: list[str],
    q: str,
    page: int | None = None,
) -> str:
    """Query string without leading ``?``. Empty when no params."""
    parts: list[str] = [f"type={quote_plus(t)}" for t in types]
    if q:
        parts.append(f"q={quote_plus(q)}")
    if page is not None and page > 1:
        parts.append(f"page={quote_plus(str(page))}")
    return "&".join(parts)


def index_path(*, types: list[str], q: str) -> str:
    qs = index_query_string(types=types, q=q, page=None)
    return f"/?{qs}" if qs else "/"


def index_search_htmx_url(types: list[str]) -> str:
    """Base URL for live search (types only; ``q`` comes from the input)."""
    qs = index_query_string(types=types, q="", page=None)
    return f"/?{qs}" if qs else "/"


def pagination_url_pattern(*, types: list[str], q: str) -> str:
    """``url_pattern`` for chirpui pagination (``{page}`` placeholder)."""
    tail = index_query_string(types=types, q=q, page=None)
    if tail:
        return f"/?page={{page}}&{tail}"
    return "/?page={page}"


def toggle_type_selection(selected: list[str], display_name: str) -> list[str]:
    """Return a new selection after toggling *display_name* (case-insensitive)."""
    key = display_name.strip().lower()
    cur = set(selected)
    if key in cur:
        cur.remove(key)
    else:
        cur.add(key)
    return sorted(cur)


async def query_pokemon(
    db,
    *,
    page: int = 1,
    per_page: int = 20,
    type_filters: list[str] | None = None,
    search: str = "",
) -> tuple[list[Pokemon], int, int]:
    offset = (page - 1) * per_page
    query = ALL_POKEMON
    count_query = Query(Pokemon, "pokemon")
    tfs = type_filters or []
    if tfs:
        or_parts = " OR ".join("(',' || types || ',') LIKE ?" for _ in tfs)
        like_params = tuple(f"%,{tf},%" for tf in tfs)
        query = query.where(f"({or_parts})", *like_params)
        count_query = count_query.where(f"({or_parts})", *like_params)
    if search:
        query = query.where("name LIKE ?", f"%{search}%")
        count_query = count_query.where("name LIKE ?", f"%{search}%")
    total = await count_query.count(db)
    results = await query.take(per_page).skip(offset).fetch(db)
    total_pages = max(math.ceil(total / per_page), 1)
    return results, total, total_pages


async def get_all_types(db) -> list[str]:
    rows = await db.fetch(_TypeRow, "SELECT DISTINCT types FROM pokemon ORDER BY types")
    all_types: set[str] = set()
    for row in rows:
        for t in row.types.split(","):
            all_types.add(t.strip())
    return sorted(all_types)


_TOKEN_RE = re.compile(r"\w+")


async def retrieve_for_rag(
    db,
    user_message: str,
    *,
    limit: int = 20,
) -> tuple[list[Pokemon], str]:
    """Cheap LIKE / token match retrieval for Professor RAG."""
    q = (user_message or "").strip().lower()
    if not q:
        rows = await ALL_POKEMON.take(limit).fetch(db)
        return rows, _format_rag_context(rows)

    like_name = f"%{q}%"
    tokens = [t for t in _TOKEN_RE.findall(q) if len(t) > 1][:8]
    where_parts = ["lower(name) = ?", "lower(name) LIKE ?"]
    params: list[object] = [q, like_name]
    for tok in tokens:
        where_parts.append("lower(types) LIKE ?")
        params.append(f"%{tok}%")
    sql = f"SELECT * FROM pokemon WHERE {' OR '.join(where_parts)} LIMIT ?"
    params.append(limit * 4)

    rows_raw = await db.fetch(Pokemon, sql, *params)
    seen: set[int] = set()
    ranked: list[Pokemon] = []
    for p in rows_raw:
        if p.id in seen:
            continue
        seen.add(p.id)
        ranked.append(p)

    def sort_key(p: Pokemon) -> tuple[int, int, int]:
        name_l = p.name.lower()
        exact = 0 if name_l == q else 1
        substr = 0 if q in name_l else 1
        return (exact, substr, p.id)

    ranked.sort(key=sort_key)
    ranked = ranked[:limit]

    if not ranked:
        fallback = await ALL_POKEMON.take(limit).fetch(db)
        return fallback, _format_rag_context(fallback)

    return ranked, _format_rag_context(ranked)


def _format_rag_context(rows: list[Pokemon]) -> str:
    lines = [
        f"#{p.id} {p.name} | types: {p.types} | "
        f"hp {p.hp} atk {p.attack} def {p.defense} "
        f"spA {p.sp_attack} spD {p.sp_defense} spd {p.speed} | "
        f"gen {p.generation} legendary {bool(p.legendary)}"
        for p in rows
    ]
    return "\n".join(lines)
