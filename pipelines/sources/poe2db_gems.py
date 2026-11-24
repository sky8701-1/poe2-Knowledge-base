"""Skill / Support / Spirit gem list parsers for poe2db."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from .common import build_entity_record, write_jsonl
from .constants import GAME_VERSION, GEM_PAGES
from .poe2db import FetchResult, Poe2DbClient

_GEM_COLOR_CLASSES = ("gem_blue", "gem_green", "gem_red")


def _extract_level(name_link: Any) -> int | None:
    nxt = name_link.next_sibling
    while nxt is not None:
        if isinstance(nxt, str):
            m = re.search(r"\((\d+)\)", nxt)
            if m:
                return int(m.group(1))
        elif getattr(nxt, "name", None) == "div" and "gem_tags" in (nxt.get("class") or []):
            break
        nxt = nxt.next_sibling
    return None


def _extract_tags(name_link: Any) -> list[str]:
    nxt = name_link.next_sibling
    while nxt is not None:
        if getattr(nxt, "name", None) == "div" and "gem_tags" in (nxt.get("class") or []):
            return [kw.get_text(strip=True) for kw in nxt.find_all("a", class_="KeywordPopups")]
        nxt = nxt.next_sibling
    return []


def parse_gem_list(
    html: str,
    entity_type: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    """Parse a poe2db gem list page into entity_revision-shaped records."""
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for a in soup.find_all("a", class_=re.compile(r"^gem_(blue|green|red)$")):
        if a.find("img") is not None:  # icon link, not the name link
            continue
        name = a.get_text(strip=True)
        href = a.get("href", "")
        if not name or not href.startswith("/us/"):
            continue
        if href in seen:
            continue
        seen.add(href)
        color = next(
            (c.replace("gem_", "") for c in (a.get("class") or []) if c in _GEM_COLOR_CLASSES),
            None,
        )
        records.append(
            build_entity_record(
                entity_type,
                name,
                {
                    "color": color,
                    "level_requirement": _extract_level(a),
                    "tags": _extract_tags(a),
                    "url": href,
                },
                source,
                game_version,
            )
        )
    return records


def collect_gems(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for slug, entity_type in GEM_PAGES:
        result = client.fetch(slug)
        records.extend(parse_gem_list(result.html, entity_type, result, game_version))
    return records


def run(client: Poe2DbClient | None = None, out: str | None = None) -> None:
    c = client or Poe2DbClient()
    records = collect_gems(c)
    path = write_jsonl(out or "data/normalized/gems.jsonl", records)
    print(f"wrote {len(records)} gem records to {path}")
