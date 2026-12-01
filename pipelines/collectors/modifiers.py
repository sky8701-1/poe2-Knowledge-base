"""Phase A Modifier Pool collector: extracts ``ModsView`` JSON into 4 relational tables.

Parses ``normal`` (prefix/suffix), ``desecrated`` (prefix/suffix), and
``corruption_upgrade`` (corrupted implicit) modifier pools from poe2db category
pages, separating stat-series ``group_id`` (for pure tag & tier progression) from
``exclusion_family`` (``ModFamilyList``, for mutual exclusion across elemental variants).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any
from urllib.parse import unquote

from bs4 import BeautifulSoup

from app.domain.identifiers import extract_poe2db_slug, slugify
from pipelines.models import (
    ModGroupRow,
    ModSpawnWeightRow,
    ModTierRow,
    ModTierStatRow,
    RelationalBundle,
    SocketableEffectRow,
    SourceRecord,
)
from pipelines.models.common import parse_stat_html_lines
from pipelines.models.modifiers import AffixType, ModDomain
from pipelines.sources.constants import GAME_VERSION
from pipelines.sources.poe2db import FetchResult, Poe2DbClient

# Category pages carrying ModsView pools: (poe2db_slug, primary_target_tag, domain)
MODIFIER_SOURCE_PAGES: list[tuple[str, str, ModDomain]] = [
    ("Wands", "wand", "item"),
    ("Staves", "staff", "item"),
    ("Sceptres", "sceptre", "item"),
    ("Claws", "claw", "item"),
    ("Daggers", "dagger", "item"),
    ("One_Hand_Swords", "one_hand_sword", "item"),
    ("One_Hand_Axes", "one_hand_axe", "item"),
    ("One_Hand_Maces", "one_hand_mace", "item"),
    ("Spears", "spear", "item"),
    ("Flails", "flail", "item"),
    ("Bows", "bow", "item"),
    ("Two_Hand_Swords", "two_hand_sword", "item"),
    ("Two_Hand_Axes", "two_hand_axe", "item"),
    ("Two_Hand_Maces", "two_hand_mace", "item"),
    ("Quarterstaves", "warstaff", "item"),
    ("Crossbows", "crossbow", "item"),
    ("Quivers", "quiver", "item"),
    ("Foci", "focus", "item"),
    ("Body_Armours_str", "str_body_armour", "item"),
    ("Body_Armours_dex", "dex_body_armour", "item"),
    ("Body_Armours_int", "int_body_armour", "item"),
    ("Body_Armours_str_dex", "str_dex_body_armour", "item"),
    ("Body_Armours_str_int", "str_int_body_armour", "item"),
    ("Body_Armours_dex_int", "dex_int_body_armour", "item"),
    ("Helmets_str", "str_helmet", "item"),
    ("Helmets_dex", "dex_helmet", "item"),
    ("Helmets_int", "int_helmet", "item"),
    ("Gloves_str", "str_gloves", "item"),
    ("Gloves_dex", "dex_gloves", "item"),
    ("Gloves_int", "int_gloves", "item"),
    ("Boots_str", "str_boots", "item"),
    ("Boots_dex", "dex_boots", "item"),
    ("Boots_int", "int_boots", "item"),
    ("Shields_str", "str_shield", "item"),
    ("Shields_dex", "dex_shield", "item"),
    ("Shields_str_dex", "str_dex_shield", "item"),
    ("Shields_str_int", "str_int_shield", "item"),
    ("Bucklers", "buckler", "item"),
    ("Amulets", "amulet", "item"),
    ("Rings", "ring", "item"),
    ("Belts", "belt", "item"),
    ("Life_Flasks", "life_flask", "flask"),
    ("Mana_Flasks", "mana_flask", "flask"),
    ("Charms", "charm", "charm"),
    ("Jewels", "jewel", "jewel"),
    ("Waystones", "waystone", "waystone"),
    ("Tablet", "tablet", "tablet"),
]

_MODSVIEW_RE = re.compile(r"new\s+ModsView\((\{.*?\})\);\s*\}\);", re.DOTALL)
_DATA_TAG_RE = re.compile(r'data-tag="([^"]+)"')
_TRAILING_TIER_DIGITS_RE = re.compile(r"[_\d]+$")


def extract_mods_view_json(html: str) -> dict[str, Any] | None:
    """Extract the embedded ``ModsView({...})`` JSON payload from a poe2db page."""
    m = _MODSVIEW_RE.search(html)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def _extract_mod_code(entry: dict[str, Any]) -> str | None:
    if entry.get("Code"):
        return str(entry["Code"]).strip()
    hover = entry.get("hover") or ""
    if "Mods" in hover:
        decoded = unquote(str(hover))
        return decoded.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].strip() or None
    if entry.get("ID"):
        return f"id_{entry['ID']}"
    return None


def _derive_series_slug(code: str | None, family_slug: str) -> str:
    """Strip trailing tier digits/underscores from ``Code`` to get the stat-line series."""
    if code and not code.startswith("id_"):
        stem = _TRAILING_TIER_DIGITS_RE.sub("", code)
        s = slugify(stem).replace("-", "_")
        if s:
            return s
    return family_slug


def _clean_affix_name(raw_name: Any) -> str | None:
    if not raw_name:
        return None
    s = str(raw_name).strip()
    if "<" in s and ">" in s:
        s = BeautifulSoup(s, "html.parser").get_text(" ", strip=True)
    return s or None


def _extract_tags(entry: dict[str, Any]) -> list[str]:
    tags: list[str] = []
    for raw_badge in entry.get("mod_no") or []:
        for m in _DATA_TAG_RE.finditer(str(raw_badge)):
            t = m.group(1).strip().lower()
            if t and t not in tags:
                tags.append(t)
    for ft in entry.get("fossil_no") or []:
        t = str(ft).strip().lower()
        if t and not t.endswith("_mod") and t not in tags:
            tags.append(t)
    return tags


def _resolve_affix_type(section: str, gen_type: str) -> AffixType | None:
    if section == "normal":
        if gen_type == "1":
            return "prefix"
        if gen_type == "2":
            return "suffix"
    elif section == "desecrated":
        if gen_type == "1":
            return "desecrated_prefix"
        if gen_type == "2":
            return "desecrated_suffix"
    elif section == "corruption_upgrade":
        return "corrupted_implicit"
    return None


def recompute_tier_ranks(tiers: list[ModTierRow]) -> list[ModTierRow]:
    """Normalize ``tier_rank`` within each ``(game_version, group_id)`` so 1 = highest ``req_ilvl``."""
    by_group: dict[tuple[str, str], list[ModTierRow]] = defaultdict(list)
    for t in tiers:
        by_group[(t.game_version, t.group_id)].append(t)

    ranked: list[ModTierRow] = []
    for group_tiers in by_group.values():
        sorted_desc = sorted(group_tiers, key=lambda x: (-x.req_ilvl, x.mod_id))
        total = len(sorted_desc)
        for idx, row in enumerate(sorted_desc, start=1):
            ranked.append(
                row.model_copy(
                    update={
                        "tier_rank": idx,
                        "tier_num": total - idx + 1 if row.tier_num == 1 and total > 1 else idx,
                    }
                )
            )
    return sorted(ranked, key=lambda x: (x.group_id, x.tier_rank, x.mod_id))


def parse_mods_view_page(
    html: str,
    target_tag: str,
    domain: ModDomain,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    """Parse ``ModsView`` from one poe2db page into relational modifier & socketable rows."""
    source_id = f"source:{source.content_hash}"
    bundle = RelationalBundle(
        sources=[
            SourceRecord(
                id=source_id,
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        ]
    )
    payload = extract_mods_view_json(html)
    if not payload:
        return bundle

    groups_by_id: dict[str, ModGroupRow] = {}
    tiers_by_id: dict[str, ModTierRow] = {}
    stats_by_mod: dict[str, list[ModTierStatRow]] = {}
    weights_by_key: dict[tuple[str, str], ModSpawnWeightRow] = {}

    for section in ("normal", "desecrated", "corruption_upgrade"):
        entries = payload.get(section) or []
        if not isinstance(entries, list):
            continue
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            gen_id = str(entry.get("ModGenerationTypeID", ""))
            affix_type = _resolve_affix_type(section, gen_id)
            if affix_type is None:
                continue

            families = entry.get("ModFamilyList") or []
            family_raw = "_".join(str(f) for f in families if f) or f"misc_{idx}"
            family_slug = slugify(family_raw).replace("-", "_")
            code = _extract_mod_code(entry)
            series_slug = _derive_series_slug(code, family_slug)
            group_id = f"mod_group:{domain}:{affix_type}:{series_slug}"

            parsed_stats = parse_stat_html_lines(str(entry.get("str") or ""))
            if not parsed_stats:
                continue

            tags = _extract_tags(entry)
            summary = " / ".join(re.sub(r"\([^)]+\)", "#", s.text) for s in parsed_stats)
            if group_id not in groups_by_id:
                groups_by_id[group_id] = ModGroupRow(
                    group_id=group_id,
                    game_version=game_version,
                    domain=domain,
                    affix_type=affix_type,
                    exclusion_family=family_slug,
                    mod_tags=tags,
                    stat_summary=summary,
                )
            else:
                merged_tags = list(dict.fromkeys(groups_by_id[group_id].mod_tags + tags))
                groups_by_id[group_id] = groups_by_id[group_id].model_copy(
                    update={"mod_tags": merged_tags}
                )

            req_ilvl = int(entry.get("Level") or 1)
            code_slug = slugify(code).replace("-", "_") if code else f"{series_slug}_ilvl{req_ilvl}_{idx}"
            mod_id = f"mod:{domain}:{affix_type}:{code_slug}"

            if mod_id not in tiers_by_id:
                tiers_by_id[mod_id] = ModTierRow(
                    mod_id=mod_id,
                    game_version=game_version,
                    group_id=group_id,
                    code=code,
                    affix_name=_clean_affix_name(entry.get("Name")),
                    tier_num=1,
                    tier_rank=1,
                    req_ilvl=req_ilvl,
                    source_id=source_id,
                )
                stats_by_mod[mod_id] = [
                    ModTierStatRow(
                        mod_id=mod_id,
                        game_version=game_version,
                        ord=ord_idx,
                        stat_template=st.text,
                        min_val_1=st.min_val_1,
                        max_val_1=st.max_val_1,
                        min_val_2=st.min_val_2,
                        max_val_2=st.max_val_2,
                        keyword_slugs=list(st.keyword_slugs),
                    )
                    for ord_idx, st in enumerate(parsed_stats)
                ]

            weight = max(int(entry.get("DropChance") or 0), 0)
            if weight > 0:
                weights_by_key[(mod_id, target_tag)] = ModSpawnWeightRow(
                    mod_id=mod_id,
                    game_version=game_version,
                    target_tag=target_tag,
                    weight=weight,
                )

    # Capture per-slot socketable / bonded effects embedded in ModsView
    seen_sock: set[tuple[str, str, str, int]] = set()
    for sock_kind in ("socketable", "bonded"):
        for entry in payload.get(sock_kind) or []:
            if not isinstance(entry, dict):
                continue
            raw_name = str(entry.get("Name") or "")
            soup = BeautifulSoup(raw_name, "html.parser")
            a = soup.find("a", href=True)
            if a is None:
                continue
            c_slug = extract_poe2db_slug(a["href"])
            if not c_slug:
                continue
            cid = f"currency:{c_slug}"
            for ord_idx, st in enumerate(parse_stat_html_lines(str(entry.get("str") or ""))):
                key = (cid, sock_kind, target_tag, ord_idx)
                if key in seen_sock:
                    continue
                seen_sock.add(key)
                bundle.socketable_effects.append(
                    SocketableEffectRow(
                        entity_id=cid,
                        game_version=game_version,
                        effect_kind=sock_kind,  # type: ignore[arg-type]
                        slot_target=target_tag,
                        ord=ord_idx,
                        stat_text=st.text,
                        min_val=st.min_val_1,
                        max_val=st.max_val_1,
                    )
                )

    bundle.mod_groups.extend(groups_by_id.values())
    bundle.mod_tiers.extend(recompute_tier_ranks(list(tiers_by_id.values())))
    for st_list in stats_by_mod.values():
        bundle.mod_tier_stats.extend(st_list)
    bundle.mod_spawn_weights.extend(weights_by_key.values())
    return bundle


def deduplicate_modifier_bundle(bundle: RelationalBundle) -> None:
    """Merge duplicate mod groups, tiers, stats, and weights across multi-page collection."""
    groups: dict[tuple[str, str], ModGroupRow] = {}
    for g in bundle.mod_groups:
        key = (g.group_id, g.game_version)
        if key not in groups:
            groups[key] = g
        else:
            merged_tags = list(dict.fromkeys(groups[key].mod_tags + g.mod_tags))
            excl = groups[key].exclusion_family or g.exclusion_family
            groups[key] = groups[key].model_copy(
                update={"mod_tags": merged_tags, "exclusion_family": excl}
            )
    bundle.mod_groups = list(groups.values())

    tiers: dict[tuple[str, str], ModTierRow] = {}
    for t in bundle.mod_tiers:
        tiers.setdefault((t.mod_id, t.game_version), t)
    bundle.mod_tiers = recompute_tier_ranks(list(tiers.values()))

    stats: dict[tuple[str, str, int], ModTierStatRow] = {}
    for st in bundle.mod_tier_stats:
        stats.setdefault((st.mod_id, st.game_version, st.ord), st)
    bundle.mod_tier_stats = list(stats.values())

    weights: dict[tuple[str, str, str], ModSpawnWeightRow] = {}
    for w in bundle.mod_spawn_weights:
        weights[(w.mod_id, w.game_version, w.target_tag)] = w
    bundle.mod_spawn_weights = list(weights.values())


def collect_all_modifiers(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
    pages: list[tuple[str, str, ModDomain]] | None = None,
) -> RelationalBundle:
    out = RelationalBundle()
    for slug, target_tag, domain in pages or MODIFIER_SOURCE_PAGES:
        res = client.fetch(slug)
        out.merge(parse_mods_view_page(res.html, target_tag, domain, res, game_version))
    deduplicate_modifier_bundle(out)
    return out
