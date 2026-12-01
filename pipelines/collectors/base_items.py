"""Phase A Base Item collector: numeric weapon/defence stats, archetype, and mod pool tags."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from app.domain.identifiers import (
    derive_attr_archetype,
    derive_mod_pool_tags,
    extract_poe2db_slug,
    normalize_item_class,
    poe2db_entity_id,
)
from pipelines.models import (
    BaseItemRow,
    EntityRelationRow,
    EntityRow,
    RelationalBundle,
    SourceRecord,
)
from pipelines.models.common import clean_inline_spacing, parse_single_stat
from pipelines.sources.constants import BASE_ITEM_PAGES, GAME_VERSION
from pipelines.sources.poe2db import FetchResult, Poe2DbClient

EXTRA_BASE_ITEM_PAGES: list[tuple[str, str]] = [
    ("Jewels", "Jewel"),
    ("Talismans", "Talisman"),
    ("Relics", "Relic"),
    ("Waystones", "Waystone"),
    ("Tablet", "Tablet"),
]

_INT_RANGE_RE = re.compile(r"(\d+)\s*(?:[—–-]|\bto\b)\s*(\d+)")
_SINGLE_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _parse_int_or_range(text: str) -> tuple[int | None, int | None]:
    m = _INT_RANGE_RE.search(text)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return (lo, hi) if lo <= hi else (hi, lo)
    m2 = _SINGLE_NUM_RE.search(text)
    if m2:
        val = int(float(m2.group(1)))
        return val, val
    return None, None


def _parse_float(text: str) -> float | None:
    m = _SINGLE_NUM_RE.search(text)
    return float(m.group(1)) if m else None


def _parse_requirements(el: Any) -> dict[str, int]:
    if el is None:
        return {}
    txt = el.get_text(" ", strip=True)
    req: dict[str, int] = {}
    m = re.search(r"Level\s+(\d+)", txt, re.IGNORECASE)
    if m:
        req["level"] = int(m.group(1))
    for pat, key in (
        (r"(\d+)\s+Str\b", "str"),
        (r"(\d+)\s+Dex\b", "dex"),
        (r"(\d+)\s+Int\b", "int"),
    ):
        m = re.search(pat, txt, re.IGNORECASE)
        if m:
            req[key] = int(m.group(1))
    return req


def parse_base_item_page(
    html: str,
    category: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    """Parse a poe2db base-item category page into strongly-typed relational rows."""
    soup = BeautifulSoup(html, "html.parser")
    bundle = RelationalBundle(
        sources=[
            SourceRecord(
                id=f"source:{source.content_hash}",
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        ]
    )
    source_id = f"source:{source.content_hash}"
    item_class = normalize_item_class(category)
    seen_ids: set[str] = set()

    for name_link in soup.find_all("a", class_=re.compile(r"\bwhiteitem\b")):
        if name_link.find("img") is not None:
            continue
        name = name_link.get_text(strip=True)
        href = name_link.get("href", "")
        if not name or not href:
            continue
        slug = extract_poe2db_slug(href)
        eid = poe2db_entity_id("base_item", href, name)
        if eid in seen_ids:
            continue
        seen_ids.add(eid)

        card = name_link.find_parent("div", class_="d-flex")
        scope = card if card is not None else name_link.parent
        img = scope.find("img") if scope else None
        icon_url = img.get("src") if img else None

        req = _parse_requirements(scope.find(class_="requirements") if scope else None)
        req_str = req.get("str", 0)
        req_dex = req.get("dex", 0)
        req_int = req.get("int", 0)
        archetype = derive_attr_archetype(req_str, req_dex, req_int)
        pool_tags = derive_mod_pool_tags(item_class, archetype)

        # Parse property lines into numeric fields
        phys_min = phys_max = ele_min = ele_max = None
        armour_min = armour_max = evasion_min = evasion_max = es_min = es_max = None
        crit_pct = aps = weapon_range = None
        reload_ms = block_pct = spirit = charm_slots = None

        for prop_el in (scope.find_all("div", class_="property") if scope else []):
            line = clean_inline_spacing(prop_el.get_text(" ", strip=True))
            low = line.lower()
            if "physical damage" in low:
                phys_min, phys_max = _parse_int_or_range(line)
            elif "elemental damage" in low or "fire damage" in low or "cold damage" in low or "lightning damage" in low:
                ele_min, ele_max = _parse_int_or_range(line)
            elif "critical hit chance" in low:
                crit_pct = _parse_float(line)
            elif "attacks per second" in low:
                aps = _parse_float(line)
            elif "weapon range" in low:
                weapon_range = _parse_float(line)
            elif "reload time" in low:
                sec = _parse_float(line)
                if sec is not None:
                    reload_ms = round(sec * 1000)
            elif low.startswith("armour"):
                armour_min, armour_max = _parse_int_or_range(line)
            elif "evasion" in low:
                evasion_min, evasion_max = _parse_int_or_range(line)
            elif "energy shield" in low:
                es_min, es_max = _parse_int_or_range(line)
            elif "block" in low:
                val = _parse_float(line)
                if val is not None:
                    block_pct = round(val)
            elif low.startswith("spirit"):
                val = _parse_float(line)
                if val is not None:
                    spirit = round(val)
            elif "charm slot" in low:
                val = _parse_float(line)
                if val is not None:
                    charm_slots = round(val)

        granted_skill_id: str | None = None
        implicit_lines: list[str] = []
        rel_seen: set[tuple[str, str]] = set()

        for imp_el in (scope.find_all("div", class_="implicitMod") if scope else []):
            raw_html = str(imp_el)
            parsed = parse_single_stat(raw_html)
            if not parsed.text:
                continue
            implicit_lines.append(parsed.text)

            # Detect granted skill link (e.g. Grants Skill: <a href="/us/Chaos_Bolt">Chaos Bolt</a>)
            skill_link = imp_el.find("a", class_=re.compile(r"^gem_"))
            if skill_link is None and "grants skill" in parsed.text.lower():
                skill_link = imp_el.find("a", href=True)
            if skill_link is not None and skill_link.get("href"):
                granted_skill_id = poe2db_entity_id("gem", skill_link.get("href"), skill_link.get_text(strip=True))
                skill_name = skill_link.get_text(strip=True)
                if skill_name:
                    bundle.entities.append(
                        EntityRow(
                            id=granted_skill_id,
                            type="gem",
                            poe2db_slug=extract_poe2db_slug(skill_link["href"]),
                            canonical_name=skill_name,
                        )
                    )
                edge_key = ("grants_skill", granted_skill_id)
                if edge_key not in rel_seen:
                    rel_seen.add(edge_key)
                    bundle.relations.append(
                        EntityRelationRow(
                            game_version=game_version,
                            from_id=eid,
                            rel_type="grants_skill",
                            to_id=granted_skill_id,
                            source_id=source_id,
                        )
                    )

            for kw in parsed.keyword_slugs:
                kw_id = f"keyword:{kw}"
                edge_key = ("mentions_keyword", kw_id)
                if edge_key not in rel_seen:
                    rel_seen.add(edge_key)
                    bundle.relations.append(
                        EntityRelationRow(
                            game_version=game_version,
                            from_id=eid,
                            rel_type="mentions_keyword",
                            to_id=kw_id,
                            source_id=source_id,
                        )
                    )

        bundle.entities.append(
            EntityRow(
                id=eid,
                type="base_item",
                poe2db_slug=slug,
                canonical_name=name,
                icon_url=icon_url,
            )
        )
        bundle.base_items.append(
            BaseItemRow(
                entity_id=eid,
                game_version=game_version,
                item_class=item_class,
                attr_archetype=archetype,  # type: ignore[arg-type]
                mod_pool_tags=pool_tags,
                req_level=req.get("level"),
                req_str=req.get("str"),
                req_dex=req.get("dex"),
                req_int=req.get("int"),
                phys_min=phys_min,
                phys_max=phys_max,
                ele_min=ele_min,
                ele_max=ele_max,
                crit_chance_pct=crit_pct,
                aps=aps,
                weapon_range=weapon_range,
                reload_time_ms=reload_ms,
                armour_min=armour_min,
                armour_max=armour_max,
                evasion_min=evasion_min,
                evasion_max=evasion_max,
                es_min=es_min,
                es_max=es_max,
                block_pct=block_pct,
                spirit=spirit,
                charm_slots=charm_slots,
                granted_skill_id=granted_skill_id,
                implicit_lines=implicit_lines,
                source_id=source_id,
                retrieved_at=source.retrieved_at,
            )
        )

    return bundle


def collect_all_base_items(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
    include_extra: bool = True,
) -> RelationalBundle:
    out = RelationalBundle()
    pages = list(BASE_ITEM_PAGES) + (EXTRA_BASE_ITEM_PAGES if include_extra else [])
    for slug, category in pages:
        res = client.fetch(slug)
        out.merge(parse_base_item_page(res.html, category, res, game_version))
    return out
