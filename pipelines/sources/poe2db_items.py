"""Unique item and base item parsers for poe2db."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from .common import build_entity_record, write_jsonl
from .constants import BASE_ITEM_PAGES, GAME_VERSION, UNIQUE_ITEM_SLUG
from .poe2db import FetchResult, Poe2DbClient


def parse_unique_items(
    html: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in soup.find_all("a", class_="UniqueItem"):
        name_el = card.find(class_="uniqueName")
        if name_el is None:
            continue
        name = name_el.get_text(strip=True)
        if not name or name in seen:
            continue
        seen.add(name)
        type_el = card.find(class_="uniqueTypeLine")
        records.append(
            build_entity_record(
                "unique_item",
                name,
                {
                    "base_type": type_el.get_text(strip=True) if type_el else None,
                    "url": card.get("href", ""),
                },
                source,
                game_version,
            )
        )
    return records


def _parse_requirements(el: Any) -> dict[str, int]:
    if el is None:
        return {}
    txt = el.get_text(" ", strip=True)
    req: dict[str, int] = {}
    m = re.search(r"Level\s+(\d+)", txt)
    if m:
        req["level"] = int(m.group(1))
    for attr, key in (("Str", "str"), ("Dex", "dex"), ("Int", "int")):
        m = re.search(rf"(\d+)\s+{attr}", txt)
        if m:
            req[key] = int(m.group(1))
    return req


def parse_base_items(
    html: str,
    category: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name_link in soup.find_all("a", class_=re.compile(r"whiteitem")):
        name = name_link.get_text(strip=True)
        href = name_link.get("href", "")
        if not name or name in seen:
            continue
        seen.add(name)
        card = name_link.find_parent("div", class_="d-flex")
        scope = card if card is not None else name_link.parent
        properties = [p.get_text(" ", strip=True) for p in scope.find_all("div", class_="property")]
        implicit = [m.get_text(" ", strip=True) for m in scope.find_all("div", class_="implicitMod")]
        records.append(
            build_entity_record(
                "base_item",
                name,
                {
                    "category": category,
                    "url": href,
                    "properties": properties,
                    "requirements": _parse_requirements(scope.find(class_="requirements")),
                    "implicit_mods": implicit,
                },
                source,
                game_version,
            )
        )
    return records


def collect_items(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    uniq = client.fetch(UNIQUE_ITEM_SLUG)
    records.extend(parse_unique_items(uniq.html, uniq, game_version))
    for slug, category in BASE_ITEM_PAGES:
        result = client.fetch(slug)
        records.extend(parse_base_items(result.html, category, result, game_version))
    return records


def run(client: Poe2DbClient | None = None, out: str | None = None) -> None:
    c = client or Poe2DbClient()
    records = collect_items(c)
    path = write_jsonl(out or "data/normalized/items.jsonl", records)
    print(f"wrote {len(records)} item records to {path}")
