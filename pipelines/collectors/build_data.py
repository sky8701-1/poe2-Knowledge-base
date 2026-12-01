"""Phase B collectors: Gems (unified ID + Level 1-40 table), Unique Items, and Passives/Ascendancy."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup

from app.domain.identifiers import extract_poe2db_slug, poe2db_entity_id
from pipelines.models import (
    AscendancyClassRow,
    EntityRelationRow,
    EntityRow,
    GemLevelRow,
    GemRow,
    PassiveNodeRow,
    RelationalBundle,
    SourceRecord,
    UniqueItemModRow,
    UniqueItemRow,
)
from pipelines.models.common import clean_inline_spacing, parse_single_stat
from pipelines.sources.constants import GAME_VERSION
from pipelines.sources.poe2db import FetchResult, Poe2DbClient
from pipelines.sources.poe2db_details import parse_gem_detail, parse_unique_detail

GEM_LIST_PAGES: list[tuple[str, str]] = [
    ("Skill_Gems", "skill"),
    ("Support_Gems", "support"),
    ("Spirit_Gems", "spirit"),
]

_NUM_RE = re.compile(r"[+-]?\d+(?:\.\d+)?")


def _parse_int(text: str) -> int | None:
    m = re.search(r"\d+", text)
    return int(m.group(0)) if m else None


def _parse_float(text: str) -> float | None:
    m = _NUM_RE.search(text)
    return float(m.group(0)) if m else None


def parse_gem_level_table(
    html: str,
    entity_id: str,
    game_version: str = GAME_VERSION,
) -> list[GemLevelRow]:
    """Extract the 1–40 ``Level Effect`` progression table from a gem detail page."""
    soup = BeautifulSoup(html, "html.parser")
    rows_out: list[GemLevelRow] = []

    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True).lower() for th in table.select("thead th")]
        if not headers or headers[0] != "level":
            continue
        for tr in table.select("tbody tr"):
            cells = [clean_inline_spacing(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
            if len(cells) < 2:
                continue
            lvl = _parse_int(cells[0])
            if lvl is None or not (1 <= lvl <= 50):
                continue

            req_level = req_str = req_dex = req_int = None
            mana_cost = spirit_cost = cooldown_ms = None
            dmg_eff: float | None = None
            stat_lines: list[str] = []
            stat_numbers: list[float] = []

            for col_idx, col_name in enumerate(headers[1:], start=1):
                if col_idx >= len(cells):
                    break
                val = cells[col_idx]
                if not val or val == "-":
                    continue
                if "require" in col_name or col_name in ("req.", "req", "char level"):
                    req_level = _parse_int(val)
                elif col_name == "str":
                    req_str = _parse_int(val)
                elif col_name == "dex":
                    req_dex = _parse_int(val)
                elif col_name == "int":
                    req_int = _parse_int(val)
                elif "mana" in col_name or col_name == "cost":
                    mana_cost = _parse_int(val)
                elif "spirit" in col_name:
                    spirit_cost = _parse_int(val)
                elif "cooldown" in col_name:
                    sec = _parse_float(val)
                    if sec is not None:
                        cooldown_ms = round(sec * 1000)
                elif "damage" in col_name and "%" in val:
                    dmg_eff = _parse_float(val)
                else:
                    stat_lines.append(f"{col_name}: {val}" if col_name else val)
                    stat_numbers.extend(float(x) for x in _NUM_RE.findall(val))

            rows_out.append(
                GemLevelRow(
                    entity_id=entity_id,
                    game_version=game_version,
                    level=lvl,
                    req_level=req_level,
                    req_str=req_str,
                    req_dex=req_dex,
                    req_int=req_int,
                    mana_cost=mana_cost,
                    spirit_cost=spirit_cost,
                    cooldown_ms=cooldown_ms,
                    damage_effectiveness_pct=dmg_eff,
                    stat_lines=stat_lines,
                    stat_numbers=stat_numbers,
                )
            )
        if rows_out:
            break

    # Deduplicate by level
    by_lvl: dict[int, GemLevelRow] = {}
    for r in rows_out:
        by_lvl.setdefault(r.level, r)
    return [by_lvl[k] for k in sorted(by_lvl)]


def parse_gem_list_and_merge(
    pages: list[tuple[str, FetchResult]],
    game_version: str = GAME_VERSION,
) -> tuple[RelationalBundle, dict[str, str]]:
    """Parse Skill/Support/Spirit gem lists into unified ``gem:<slug>`` entities (no dual counting)."""
    bundle = RelationalBundle()
    entities_by_id: dict[str, EntityRow] = {}
    gems_by_id: dict[str, GemRow] = {}
    urls_by_id: dict[str, str] = {}

    for gem_kind, source in pages:
        sid = f"source:{source.content_hash}"
        bundle.sources.append(
            SourceRecord(
                id=sid,
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        )
        soup = BeautifulSoup(source.html, "html.parser")
        for a in soup.find_all("a", class_=re.compile(r"^gem_(blue|green|red|white)$")):
            if a.find("img") is not None:
                continue
            name = a.get_text(strip=True)
            href = a.get("href", "")
            if not name or not href:
                continue
            slug = extract_poe2db_slug(href)
            eid = poe2db_entity_id("gem", href, name)
            color = next(
                (c.replace("gem_", "") for c in (a.get("class") or []) if c.startswith("gem_")),
                None,
            )

            # Extract level & tags next to link
            req_lvl: int | None = None
            tags: list[str] = []
            nxt: Any = a.next_sibling
            while nxt is not None:
                if isinstance(nxt, str):
                    m = re.search(r"\((\d+)\)", nxt)
                    if m and req_lvl is None:
                        req_lvl = int(m.group(1))
                elif getattr(nxt, "name", None) == "div" and "gem_tags" in (nxt.get("class") or []):
                    tags = [kw.get_text(strip=True) for kw in nxt.find_all("a", class_="KeywordPopups")]
                    break
                nxt = nxt.next_sibling

            is_meta = "Meta" in tags or "Trigger" in tags
            if eid in gems_by_id:
                # Dual-listed gem (e.g. Cast on Critical in both Skill_Gems and Spirit_Gems)
                prev = gems_by_id[eid]
                merged_kind = "spirit" if "spirit" in (prev.gem_kind, gem_kind) else prev.gem_kind
                merged_tags = list(dict.fromkeys(prev.tags + tags))
                gems_by_id[eid] = prev.model_copy(
                    update={
                        "gem_kind": merged_kind,
                        "is_meta": True,
                        "tags": merged_tags,
                    }
                )
                continue

            urls_by_id[eid] = href
            entities_by_id[eid] = EntityRow(
                id=eid,
                type="gem",
                poe2db_slug=slug,
                canonical_name=name,
            )
            gems_by_id[eid] = GemRow(
                entity_id=eid,
                game_version=game_version,
                gem_kind=gem_kind,  # type: ignore[arg-type]
                is_meta=is_meta,
                color=color,  # type: ignore[arg-type]
                req_level=req_lvl,
                tags=tags,
                source_id=sid,
                retrieved_at=source.retrieved_at,
            )

    bundle.entities.extend(entities_by_id.values())
    bundle.gems.extend(gems_by_id.values())
    return bundle, urls_by_id


def enrich_gem_with_detail_html(
    gem: GemRow,
    detail_html: str,
    source: FetchResult,
) -> tuple[GemRow, list[GemLevelRow], list[EntityRelationRow]]:
    """Enrich a ``GemRow`` with detail-page properties, 1–40 levels, and recommended supports."""
    d = parse_gem_detail(detail_html)
    sid = f"source:{source.content_hash}"

    tier = spirit_res = cast_ms = atk_spd = None
    crit_pct: float | None = None
    mana_text: str | None = None
    for p in d.get("properties", []):
        low = p.lower()
        if low.startswith("tier:"):
            tier = _parse_int(p)
        elif low.startswith("reservation:") and "spirit" in low:
            spirit_res = _parse_int(p)
        elif low.startswith("cast time:"):
            sec = _parse_float(p)
            if sec is not None:
                cast_ms = round(sec * 1000)
        elif low.startswith("cost:"):
            mana_text = p.split(":", 1)[-1].strip()
        elif "critical" in low:
            crit_pct = _parse_float(p)
        elif "attack speed" in low:
            atk_spd = _parse_int(p)

    merged_tags = list(dict.fromkeys(gem.tags + d.get("tags", [])))
    updated = gem.model_copy(
        update={
            "tier": tier,
            "req_level": gem.req_level if gem.req_level is not None else d.get("level_min"),
            "cast_time_ms": cast_ms,
            "crit_chance_pct": crit_pct,
            "attack_speed_pct": atk_spd,
            "spirit_reservation": spirit_res,
            "mana_cost_text": mana_text,
            "tags": merged_tags,
            "description_lines": d.get("description", []),
            "quality_lines": d.get("quality", []),
            "is_lineage": "Lineage" in merged_tags,
            "source_id": sid,
        }
    )

    levels = parse_gem_level_table(detail_html, gem.entity_id, gem.game_version)

    # Extract recommended support gems if present
    soup = BeautifulSoup(detail_html, "html.parser")
    relations: list[EntityRelationRow] = []
    seen_sup: set[str] = set()
    for a in soup.select("a.gem_red, a.gem_green, a.gem_blue"):
        if a.find("img") is not None:
            continue
        sup_href = a.get("href", "")
        if not sup_href:
            continue
        sup_id = poe2db_entity_id("gem", sup_href)
        if sup_id != gem.entity_id and sup_id not in seen_sup:
            # Check if inside a Recommended Support section
            hdr = a.find_previous("h5", class_="card-header")
            if hdr and "recommended support" in hdr.get_text(" ", strip=True).lower():
                seen_sup.add(sup_id)
                relations.append(
                    EntityRelationRow(
                        game_version=gem.game_version,
                        from_id=gem.entity_id,
                        rel_type="recommended_support",
                        to_id=sup_id,
                        ord=len(relations),
                        source_id=sid,
                    )
                )

    return updated, levels, relations


def parse_unique_list_page(
    html: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
    is_cultivated: bool = False,
) -> tuple[RelationalBundle, dict[str, str]]:
    """Parse ``/us/Unique_item`` or ``/us/Cultivated`` into ``UniqueItemRow`` entries."""
    sid = f"source:{source.content_hash}"
    bundle = RelationalBundle(
        sources=[
            SourceRecord(
                id=sid,
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        ]
    )
    urls_by_id: dict[str, str] = {}
    seen: set[str] = set()
    soup = BeautifulSoup(html, "html.parser")

    for card in soup.find_all("a", class_="UniqueItem"):
        name_el = card.find(class_="uniqueName")
        if name_el is None:
            continue
        name = name_el.get_text(strip=True)
        href = card.get("href", "")
        if not name or not href:
            continue
        slug = extract_poe2db_slug(href)
        eid = poe2db_entity_id("unique_item", href, name)
        if eid in seen:
            continue
        seen.add(eid)
        urls_by_id[eid] = href

        type_el = card.find(class_="uniqueTypeLine")
        base_name = type_el.get_text(strip=True) if type_el else None
        base_eid = poe2db_entity_id("base_item", base_name.replace(" ", "_"), base_name) if base_name else None

        bundle.entities.append(
            EntityRow(
                id=eid,
                type="unique_item",
                poe2db_slug=slug,
                canonical_name=name,
            )
        )
        bundle.unique_items.append(
            UniqueItemRow(
                entity_id=eid,
                game_version=game_version,
                base_entity_id=base_eid,
                base_type_name=base_name,
                is_cultivated=is_cultivated,
                source_id=sid,
                retrieved_at=source.retrieved_at,
            )
        )

    return bundle, urls_by_id


def parse_unique_detail_mods(
    entity_id: str,
    detail_html: str,
    game_version: str = GAME_VERSION,
) -> tuple[int | None, str | None, list[UniqueItemModRow]]:
    """Extract requirement level, flavour text, and typed implicit/explicit mod rows."""
    soup = BeautifulSoup(detail_html, "html.parser")
    req_el = soup.find("div", class_="requirements")
    req_level = _parse_int(req_el.get_text(" ", strip=True)) if req_el else None
    flavour_el = soup.find("div", class_="FlavourText") or soup.find("div", class_="fst-italic")
    flavour = clean_inline_spacing(flavour_el.get_text(" ", strip=True)) if flavour_el else None

    d = parse_unique_detail(detail_html)
    mods: list[UniqueItemModRow] = []
    for mod_kind, raw_list in (("implicit", d["implicit_mods"]), ("explicit", d["explicit_mods"])):
        for ord_idx, raw_line in enumerate(raw_list):
            st = parse_single_stat(raw_line)
            if not st.text:
                continue
            mods.append(
                UniqueItemModRow(
                    entity_id=entity_id,
                    game_version=game_version,
                    mod_kind=mod_kind,  # type: ignore[arg-type]
                    ord=ord_idx,
                    template_text=st.text,
                    min_val_1=st.min_val_1,
                    max_val_1=st.max_val_1,
                    min_val_2=st.min_val_2,
                    max_val_2=st.max_val_2,
                    keyword_slugs=list(st.keyword_slugs),
                )
            )
    return req_level, flavour, mods


def parse_passive_page(
    html: str,
    node_kind: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    """Parse ``/us/Keystone`` or ``/us/Notable`` into ``PassiveNodeRow`` entries."""
    sid = f"source:{source.content_hash}"
    bundle = RelationalBundle(
        sources=[
            SourceRecord(
                id=sid,
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        ]
    )
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()

    for card in soup.select("div.d-flex.border-top"):
        links = [a for a in card.find_all("a", href=True) if a.find("img") is None and a.get_text(strip=True)]
        if not links:
            continue
        a = links[0]
        name = a.get_text(strip=True)
        href = a.get("href", "")
        if not name or not href:
            continue
        slug = extract_poe2db_slug(href)
        eid = poe2db_entity_id("passive", href, name)
        if eid in seen:
            continue
        seen.add(eid)

        img = card.find("img")
        icon_url = img.get("src") if img else None
        stats = [
            clean_inline_spacing(el.get_text(" ", strip=True))
            for el in card.find_all("div", class_=re.compile(r"(explicitMod|implicitMod)"))
            if clean_inline_spacing(el.get_text(" ", strip=True))
        ]
        flavour_el = card.find("div", class_="FlavourText") or card.find("div", class_="fst-italic")
        flavour = clean_inline_spacing(flavour_el.get_text(" ", strip=True)) if flavour_el else None

        bundle.entities.append(
            EntityRow(
                id=eid,
                type="passive",
                poe2db_slug=slug,
                canonical_name=name,
                icon_url=icon_url,
            )
        )
        bundle.passives.append(
            PassiveNodeRow(
                entity_id=eid,
                game_version=game_version,
                node_kind=node_kind,  # type: ignore[arg-type]
                stat_lines=stats,
                flavour_or_reminder=flavour,
                source_id=sid,
            )
        )

    return bundle


def parse_ascendancy_page(
    html: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    """Parse ``/us/Ascendancy_class`` into ``AscendancyClassRow`` entries."""
    sid = f"source:{source.content_hash}"
    bundle = RelationalBundle(
        sources=[
            SourceRecord(
                id=sid,
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        ]
    )
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    for tr in soup.select("table tbody tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        a = tds[0].find("a", href=True)
        if a is None:
            continue
        name = a.get_text(strip=True)
        href = a.get("href", "")
        if not name or not href:
            continue
        slug = extract_poe2db_slug(href)
        eid = poe2db_entity_id("ascendancy", href, name)
        if eid in seen:
            continue
        seen.add(eid)
        base_cls = clean_inline_spacing(tds[1].get_text(" ", strip=True)) or "Unknown"
        summary = clean_inline_spacing(tds[2].get_text(" ", strip=True)) if len(tds) > 2 else None
        bundle.entities.append(
            EntityRow(
                id=eid,
                type="ascendancy",
                poe2db_slug=slug,
                canonical_name=name,
            )
        )
        bundle.ascendancies.append(
            AscendancyClassRow(
                entity_id=eid,
                game_version=game_version,
                base_class=base_cls,
                summary=summary,
                source_id=sid,
            )
        )
    return bundle


def collect_phase_b(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
    fetch_details: bool = False,
) -> RelationalBundle:
    out = RelationalBundle()
    gem_pages = [(kind, client.fetch(slug)) for slug, kind in GEM_LIST_PAGES]
    gem_bundle, gem_urls = parse_gem_list_and_merge(gem_pages, game_version)
    if fetch_details:
        updated_gems: list[GemRow] = []
        for g in gem_bundle.gems:
            url = gem_urls.get(g.entity_id)
            if not url:
                updated_gems.append(g)
                continue
            r = client.fetch(url)
            gem_bundle.sources.append(
                SourceRecord(
                    id=f"source:{r.content_hash}",
                    url=r.url,
                    kind="thirdparty",
                    retrieved_at=r.retrieved_at,
                    content_hash=r.content_hash,
                )
            )
            g2, lvls, rels = enrich_gem_with_detail_html(g, r.html, r)
            updated_gems.append(g2)
            gem_bundle.gem_levels.extend(lvls)
            gem_bundle.relations.extend(rels)
        gem_bundle.gems = updated_gems
    out.merge(gem_bundle)

    uniq_res = client.fetch("Unique_item")
    uniq_bundle, uniq_urls = parse_unique_list_page(uniq_res.html, uniq_res, game_version, is_cultivated=False)
    if fetch_details:
        updated_uniques: list[UniqueItemRow] = []
        for u in uniq_bundle.unique_items:
            url = uniq_urls.get(u.entity_id)
            if not url:
                updated_uniques.append(u)
                continue
            r = client.fetch(url)
            uniq_bundle.sources.append(
                SourceRecord(
                    id=f"source:{r.content_hash}",
                    url=r.url,
                    kind="thirdparty",
                    retrieved_at=r.retrieved_at,
                    content_hash=r.content_hash,
                )
            )
            req_lvl, flavour, mods = parse_unique_detail_mods(u.entity_id, r.html, game_version)
            updated_uniques.append(u.model_copy(update={"req_level": req_lvl, "flavour_text": flavour}))
            uniq_bundle.unique_item_mods.extend(mods)
        uniq_bundle.unique_items = updated_uniques
    out.merge(uniq_bundle)

    ks = client.fetch("Keystone")
    out.merge(parse_passive_page(ks.html, "keystone", ks, game_version))
    nt = client.fetch("Notable")
    out.merge(parse_passive_page(nt.html, "notable", nt, game_version))
    asc = client.fetch("Ascendancy_class")
    out.merge(parse_ascendancy_page(asc.html, asc, game_version))
    return out
