"""Corruption (Vaal) enchantment modifier extraction from /us/Corrupted."""

from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup

from app.domain.identifiers import slugify
from .common import read_jsonl, write_jsonl
from .constants import GAME_VERSION
from .poe2db import Poe2DbClient

CORRUPTED_SLUG = "Corrupted"


_EXCLUDE = ("destroys the item", "Essences", "Beacons", "Nexuses", "Monster in", "Monsters in")


def _is_corruption_enchant(text: str) -> bool:
    if any(x in text for x in _EXCLUDE):
        return False
    stripped = text.strip()
    if "Grants Skill" in text:
        return True
    if stripped.startswith("+") and "Spirit" in text:
        return True
    return "Corrupted" in text and ("Item" in text or "Skill Gems" in text)


def parse_corruption_mods(html: str, source_url: str) -> list[str]:
    """Extract corruption enchantment modifiers (item-related only).

    The ``/us/Corrupted`` page lists enchantments, outcomes and atlas passives in
    one unheaded block; we keep item-related enchantment lines and drop
    outcomes/atlas entries.
    """
    soup = BeautifulSoup(html, "html.parser")
    mods: list[str] = []
    seen: set[str] = set()
    for el in soup.find_all("div", class_="implicitMod"):
        t = el.get_text(" ", strip=True)
        if t and _is_corruption_enchant(t) and t not in seen:
            seen.add(t)
            mods.append(t)
    return mods


def build_corruption_records(
    mods: list[str],
    source_hash: str,
    retrieved_at: str,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for i, text in enumerate(mods):
        records.append(
            {
                "entity_id": f"mod:corruption-{slugify(text)[:60]}",
                "entity_type": "mod",
                "name": text,
                "game_version": game_version,
                "schema_version": 1,
                "source_ids": [f"source:{source_hash}"],
                "retrieved_at": retrieved_at,
                "verification_status": "pending",
                "content": {"category": "corruption_implicit", "text": text, "ord": i},
            }
        )
    return records


def collect_corruption(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    r = client.fetch(CORRUPTED_SLUG)
    mods = parse_corruption_mods(r.html, r.url)
    return build_corruption_records(mods, r.content_hash, r.retrieved_at, game_version)


def run(client: Poe2DbClient | None = None, out: str | None = None) -> None:
    c = client or Poe2DbClient()
    records = collect_corruption(c)
    write_jsonl(out or "data/normalized/corruption_mods.jsonl", records)
    print(f"wrote {len(records)} corruption mod records")
