#!/usr/bin/env python3
"""Populate enriched `pokemon` columns from PokéAPI (run after migrations)."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

import httpx

_BASE = "https://pokeapi.co/api/v2"
# Polite throttle (~20 req/s)
_RPS = 20.0
_SEM = asyncio.Semaphore(25)


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _db_path() -> Path:
    raw = os.environ.get("SQLITE_PATH", str(_repo_root() / "src/chirp_demo_pokedex/pokedex.db"))
    return Path(raw).expanduser().resolve()


def _format_evolution_trigger(details: dict) -> str | None:
    if not details:
        return None
    if details.get("min_level"):
        return f"Level {details['min_level']}"
    if details.get("min_happiness"):
        return f"Happiness {details['min_happiness']}"
    if details.get("min_affection"):
        return f"Affection {details['min_affection']}"
    if details.get("item"):
        return f"Use {details['item']['name'].replace('-', ' ').title()}"
    if details.get("held_item"):
        return f"Trade w/ {details['held_item']['name'].replace('-', ' ').title()}"
    if details.get("trade_species"):
        return "Trade"
    if details.get("location"):
        return "Location"
    if details.get("time_of_day"):
        t = (details.get("time_of_day") or "").strip()
        return t.title() if t else None
    if details.get("known_move"):
        return f"Knows {details['known_move']['name'].replace('-', ' ').title()}"
    return "Evolve"


def _flatten_evolution_chain(chain: dict) -> list[dict[str, str | int | None]]:
    out: list[dict[str, str | int | None]] = []

    def walk(node: dict, trigger: str | None) -> None:
        url = node["species"]["url"]
        pid = int(url.rstrip("/").split("/")[-1])
        name = node["species"]["name"]
        out.append({"id": pid, "name": name, "trigger": trigger})
        for evo in node.get("evolves_to", []):
            det = evo.get("evolution_details", [{}])[0] if evo.get("evolution_details") else {}
            walk(evo, _format_evolution_trigger(det))

    walk(chain, None)
    return out


def _pick_flavor(entries: list[dict]) -> str:
    for e in entries:
        if e.get("language", {}).get("name") == "en":
            return " ".join((e.get("flavor_text") or "").replace("\f", " ").split())
    return ""


def _pick_genus(genera: list[dict]) -> str:
    for g in genera:
        if g.get("language", {}).get("name") == "en":
            return (g.get("genus") or "").strip()
    return ""


def _format_abilities(slots: list[dict]) -> str:
    parts: list[str] = []
    for slot in sorted(slots, key=lambda x: x.get("slot", 0)):
        name = slot["ability"]["name"]
        if slot.get("is_hidden"):
            parts.append(f"{name}*")
        else:
            parts.append(name)
    return ",".join(parts)


async def _get_json(client: httpx.AsyncClient, url: str) -> dict:
    async with _SEM:
        await asyncio.sleep(1.0 / _RPS)
        r = await client.get(url, timeout=60.0)
        r.raise_for_status()
        return r.json()


async def _enrich_one(
    client: httpx.AsyncClient,
    conn: sqlite3.Connection,
    pid: int,
    chain_cache: dict[str, str],
) -> None:
    pj = await _get_json(client, f"{_BASE}/pokemon/{pid}")
    sj = await _get_json(client, f"{_BASE}/pokemon-species/{pid}")

    height = int(pj.get("height") or 0)
    weight = int(pj.get("weight") or 0)
    base_xp = int(pj.get("base_experience") or 0)
    abilities = _format_abilities(pj.get("abilities") or [])

    flavor = _pick_flavor(sj.get("flavor_text_entries") or [])
    genus = _pick_genus(sj.get("genera") or [])
    capture = int(sj.get("capture_rate") or 0)
    happy = int(sj.get("base_happiness") or 0)
    growth = (sj.get("growth_rate") or {}).get("name") or ""
    habitat = (sj.get("habitat") or {}).get("name") or ""
    egg_groups = ",".join(eg["name"] for eg in (sj.get("egg_groups") or []))
    gender_rate = int(sj.get("gender_rate") if sj.get("gender_rate") is not None else -1)
    hatch = int(sj.get("hatch_counter") or 0)
    color = (sj.get("color") or {}).get("name") or ""
    shape = (sj.get("shape") or {}).get("name") or ""
    mythical = 1 if sj.get("is_mythical") else 0
    baby = 1 if sj.get("is_baby") else 0

    ev_url = (sj.get("evolution_chain") or {}).get("url") or ""
    if ev_url and ev_url not in chain_cache:
        cj = await _get_json(client, ev_url)
        flat = _flatten_evolution_chain(cj.get("chain") or {})
        chain_cache[ev_url] = json.dumps(flat)
    evo_json = chain_cache.get(ev_url, "[]")

    conn.execute(
        """
        UPDATE pokemon SET
            height = ?, weight = ?, abilities = ?, base_experience = ?,
            genus = ?, flavor_text = ?, capture_rate = ?, base_happiness = ?,
            growth_rate = ?, habitat = ?, egg_groups = ?, gender_rate = ?,
            hatch_counter = ?, color = ?, shape = ?, is_mythical = ?, is_baby = ?,
            evolution_chain = ?
        WHERE id = ?
        """,
        (
            height,
            weight,
            abilities,
            base_xp,
            genus,
            flavor,
            capture,
            happy,
            growth,
            habitat,
            egg_groups,
            gender_rate,
            hatch,
            color,
            shape,
            mythical,
            baby,
            evo_json,
            pid,
        ),
    )


async def _main_async() -> None:
    db = _db_path()
    if not db.exists():
        print(f"Database not found: {db}", file=sys.stderr)
        sys.exit(1)

    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT id FROM pokemon ORDER BY id").fetchall()
    ids = [r[0] for r in rows]
    if not ids:
        print("No pokemon rows.", file=sys.stderr)
        sys.exit(1)

    chain_cache: dict[str, str] = {}
    async with httpx.AsyncClient(headers={"User-Agent": "chirp-demo-pokedex-enrich/1.0"}) as client:
        for i, pid in enumerate(ids, start=1):
            await _enrich_one(client, conn, pid, chain_cache)
            conn.commit()
            if i % 50 == 0 or i == len(ids):
                print(f"Enriched {i}/{len(ids)} (id {pid})", flush=True)

    conn.close()
    print("Done.")


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
