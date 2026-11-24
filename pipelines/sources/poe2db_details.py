"""Gem and unique-item detail page parsers.

Gem detail page (``/us/<Gem>``) document order:
  property[tags] -> property[Tier] -> property[Level] -> property[Cost] ->
  property[Cast Time] -> requirements -> explicitMod (real description) ->
  explicitMod (internal, bracketed) -> quality-text -> qualityMod ->
  secondaryQualityMod -> MTX skins (implicitMod "Your X becomes ...").

Unique detail page (``/us/<Unique>``):
  implicitMod (gameplay) + explicitMod (gameplay) + Stats (flavor, skipped).
"""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from .common import build_entity_record, read_jsonl, write_jsonl
from .constants import GAME_VERSION
from .poe2db import FetchResult, Poe2DbClient

_BRACKET_RE = re.compile(r"\[|\]")
_MTX_RE = re.compile(r"\bbecomes?\b", re.I)


def _is_internal(text: str) -> bool:
    """Internal data lines carry bracketed values or internal-keyword prefixes."""
    t = text.strip()
    if _BRACKET_RE.search(t):
        return True
    low = t.lower()
    return low.startswith(("base_", "pvp", "display", "monster", "map", "area", "found"))


def _first_property_tags(soup: BeautifulSoup) -> list[str]:
    prop = soup.find("div", class_="property")
    if prop is None:
        return []
    return [a.get_text(strip=True) for a in prop.find_all("a", class_="KeywordPopups")]


def _property_lines(soup: BeautifulSoup) -> list[str]:
    out = []
    for p in soup.find_all("div", class_="property"):
        t = p.get_text(" ", strip=True)
        if t and not any(a.get_text(strip=True) for a in p.find_all("a", class_="KeywordPopups")):
            out.append(t)
    return out


def _is_summary_prop(t: str) -> bool:
    """Keep only the top summary properties, excluding MTX skin costs."""
    if "Skin" in t:
        return False
    if t.startswith("Cost:") and "(" not in t:  # MTX bare "Cost: 90"
        return False
    return bool(re.match(r"^(Level|Cost|Cast Time|Tier|Cooldown|Attack|Reservation)\b", t))


def _requirements_text(soup: BeautifulSoup) -> str | None:
    req = soup.find("div", class_="requirements")
    return req.get_text(" ", strip=True) if req else None


def _parse_level_range(text: str | None) -> tuple[int | None, int | None]:
    if not text:
        return None, None
    m = re.search(r"Level\s*\((\d+)\s*[—–-]\s*(\d+)\)", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None


def parse_gem_detail(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    tags = _first_property_tags(soup)
    props = [p for p in _property_lines(soup) if _is_summary_prop(p)]
    req_text = _requirements_text(soup)

    description: list[str] = []
    quality: list[str] = []
    for el in soup.find_all("div", class_="explicitMod"):
        t = el.get_text(" ", strip=True)
        if t and not _is_internal(t):
            description.append(t)
    for el in soup.find_all("div", class_="qualityMod") + soup.find_all("div", class_="secondaryQualityMod"):
        t = el.get_text(" ", strip=True)
        if t:
            quality.append(t)

    level_min, level_max = _parse_level_range(" ".join(props) + " " + (req_text or ""))
    return {
        "tags": tags,
        "properties": props,
        "requirements": req_text,
        "description": description,
        "quality": quality,
        "level_min": level_min,
        "level_max": level_max,
    }


def parse_unique_detail(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    implicit = [
        el.get_text(" ", strip=True)
        for el in soup.find_all("div", class_="implicitMod")
        if el.get_text(" ", strip=True) and not _MTX_RE.search(el.get_text(" ", strip=True))
    ]
    explicit = [
        el.get_text(" ", strip=True)
        for el in soup.find_all("div", class_="explicitMod")
        if el.get_text(" ", strip=True) and not _is_internal(el.get_text(" ", strip=True))
    ]
    return {"implicit_mods": implicit, "explicit_mods": explicit}


# -- collectors ---------------------------------------------------------------

def collect_gem_details(
    client: Poe2DbClient,
    gems_path: str = "data/normalized/gems.jsonl",
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    gems = read_jsonl(gems_path)
    out: list[dict[str, Any]] = []
    for g in gems:
        url = g["content"].get("url")
        if not url:
            out.append(g)
            continue
        r = client.fetch(url)
        detail = parse_gem_detail(r.html)
        content = dict(g["content"])
        content.update({k: v for k, v in detail.items() if k not in ("level_min", "level_max")})
        if not content.get("tags") and detail["tags"]:
            content["tags"] = detail["tags"]
        if content.get("level_requirement") is None and detail.get("level_min") is not None:
            content["level_requirement"] = detail["level_min"]
        g2 = dict(g)
        g2["content"] = content
        g2["source_ids"] = sorted(set(g["source_ids"] + [f"source:{r.content_hash}"]))
        out.append(g2)
    return out


def collect_unique_details(
    client: Poe2DbClient,
    items_path: str = "data/normalized/items.jsonl",
    game_version: str = GAME_VERSION,
) -> list[dict[str, Any]]:
    items = [i for i in read_jsonl(items_path) if i.get("entity_type") == "unique_item"]
    out: list[dict[str, Any]] = []
    for it in items:
        url = it["content"].get("url")
        if not url:
            out.append(it)
            continue
        r = client.fetch(url)
        detail = parse_unique_detail(r.html)
        content = dict(it["content"])
        content.update(detail)
        i2 = dict(it)
        i2["content"] = content
        i2["source_ids"] = sorted(set(it["source_ids"] + [f"source:{r.content_hash}"]))
        out.append(i2)
    return out
