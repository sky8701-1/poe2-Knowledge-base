"""Phase A Currency, Essence, Omen, Rune, Catalyst, and Crafting Recipe collector."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from app.domain.identifiers import extract_poe2db_slug, poe2db_entity_id, slugify
from pipelines.models import (
    CraftingRecipeInputRow,
    CraftingRecipeRow,
    CurrencyRow,
    EntityRow,
    RelationalBundle,
    SocketableEffectRow,
    SourceRecord,
)
from pipelines.models.common import clean_inline_spacing, parse_single_stat
from pipelines.models.crafting import CurrencyCategory
from pipelines.sources.constants import GAME_VERSION
from pipelines.sources.poe2db import FetchResult, Poe2DbClient

CURRENCY_SOURCE_PAGES: list[tuple[str, CurrencyCategory]] = [
    ("Stackable_Currency", "orb"),
    ("Essence", "essence"),
    ("Omen", "omen"),
    ("Runes", "rune"),
    ("Augment", "augment"),
    ("Catalysts", "catalyst"),
    ("Liquid_Emotions", "liquid_emotion"),
    ("Splinter", "splinter"),
]

_STACK_RE = re.compile(r"Stack Size:\s*(?:\d+\s*/\s*)?(\d+)", re.IGNORECASE)
_LEVEL_REQ_RE = re.compile(r"Level\s+(\d+)", re.IGNORECASE)
_MIN_MOD_ILVL_RE = re.compile(r"minimum(?:\s+modifier)?\s+level(?:\s+of)?\s+(\d+)", re.IGNORECASE)

_KNOWN_CRAFT_TAGS: tuple[tuple[str, str], ...] = (
    ("physical", "physical"),
    ("fire", "fire"),
    ("cold", "cold"),
    ("lightning", "lightning"),
    ("chaos", "chaos"),
    ("elemental", "elemental"),
    ("caster", "caster"),
    ("spell", "caster"),
    ("attack", "attack"),
    ("speed", "speed"),
    ("critical", "critical"),
    ("life", "life"),
    ("mana", "mana"),
    ("defence", "defences"),
    ("defense", "defences"),
    ("armour", "defences"),
    ("evasion", "defences"),
    ("energy shield", "defences"),
    ("attribute", "attribute"),
    ("minion", "minion"),
    ("ailment", "ailment"),
)

_SLOT_PREFIX_RE = re.compile(
    r"^(Martial Weapon|Martial Weapons|Wand or Staff|Caster Weapon|Weapon|Weapons|"
    r"Body Armour|Armour|Helmet|Gloves|Boots|Shield|Focus|Bow|Crossbow|Jewellery|"
    r"Belt[,\sA-Za-z]*)\s*:\s*(.+)$",
    re.IGNORECASE,
)


def _infer_tags_from_text(text: str) -> list[str]:
    low = text.lower()
    found: list[str] = []
    for needle, tag in _KNOWN_CRAFT_TAGS:
        if re.search(rf"\b{re.escape(needle)}\b", low) and tag not in found:
            found.append(tag)
    return found


def _infer_category(default_category: CurrencyCategory, name: str, link_classes: list[str]) -> CurrencyCategory:
    low = name.lower()
    cls_set = {c.lower() for c in link_classes}
    if "omen" in cls_set or low.startswith("omen of "):
        return "omen"
    if "soulcore" in cls_set:
        if "soul core" in low:
            return "soul_core"
        if "rune" in low:
            return "rune"
        if default_category in ("orb", "rune"):
            return "rune"
    if "essence" in low and default_category in ("orb", "essence"):
        return "essence"
    if "catalyst" in low:
        return "catalyst"
    if "splinter" in low:
        return "splinter"
    return default_category


def _infer_essence_tier(name: str) -> str:
    low = name.lower()
    if low.startswith("lesser "):
        return "lesser"
    if low.startswith("greater "):
        return "greater"
    if low.startswith("perfect "):
        return "perfect"
    if any(x in low for x in ("abyss", "delirium", "horror", "hysteria", "insanity")):
        return "corrupted"
    return "normal"


def _infer_omen_rules(name: str, effect_text: str) -> tuple[str | None, str | None, str | None]:
    low_name = name.lower()
    low_eff = effect_text.lower()

    trigger: str | None = None
    for needle, cur_slug in (
        ("exalt", "exalted_orb"),
        ("annul", "annulment_orb"),
        ("chaos", "chaos_orb"),
        ("regal", "regal_orb"),
        ("alchemy", "orb_of_alchemy"),
        ("vaal", "vaal_orb"),
        ("corrupt", "vaal_orb"),
    ):
        if needle in low_name or needle in low_eff:
            trigger = cur_slug
            break

    if trigger is None:
        return None, None, None

    scope = "any"
    if "sinistral" in low_name or "only prefix" in low_eff or "prefix modifiers" in low_eff:
        scope = "prefix"
    elif "dextral" in low_name or "only suffix" in low_eff or "suffix modifiers" in low_eff:
        scope = "suffix"

    rule = "standard"
    if "whittling" in low_name or "lowest level" in low_eff:
        rule = "lowest_ilvl"
    elif "homogenis" in low_name or "homogeniz" in low_name or "same type" in low_eff or "matching" in low_eff:
        rule = "matching_tags"
    elif "greater " in low_name or "twice" in low_eff or "two " in low_eff:
        rule = "double_action"

    return trigger, scope, rule


def _infer_orb_min_ilvl(name: str, effect_text: str) -> int | None:
    m = _MIN_MOD_ILVL_RE.search(effect_text)
    if m:
        return int(m.group(1))
    low = name.lower()
    if low.startswith("greater ") and "orb" in low:
        return 35
    if low.startswith("perfect ") and "orb" in low:
        return 50
    return None


def _normalize_slot_label(raw_slot: str) -> str:
    low = raw_slot.strip().lower()
    if "martial" in low:
        return "martial_weapon"
    if "wand" in low or "staff" in low or "caster" in low:
        return "caster_weapon"
    if "jewellery" in low and "belt" not in low:
        return "jewellery"
    return slugify(low).replace("-", "_")


def parse_currency_page(
    html: str,
    default_category: CurrencyCategory,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    """Parse a poe2db currency/essence/omen/rune/catalyst list page."""
    soup = BeautifulSoup(html, "html.parser")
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
    seen_ids: set[str] = set()

    for card in soup.select("div.d-flex.border-top"):
        links = [a for a in card.find_all("a", href=True) if a.find("img") is None and a.get_text(strip=True)]
        if not links:
            continue
        name_link = links[0]
        name = name_link.get_text(strip=True)
        href = name_link.get("href", "")
        if not name or not href:
            continue

        slug = extract_poe2db_slug(href)
        eid = poe2db_entity_id("currency", href, name)
        if eid in seen_ids:
            continue
        seen_ids.add(eid)

        img = card.find("img")
        icon_url = img.get("src") if img else None

        category = _infer_category(default_category, name, list(name_link.get("class") or []))

        full_text = clean_inline_spacing(card.get_text(" ", strip=True))
        m_stack = _STACK_RE.search(full_text)
        stack_size = int(m_stack.group(1)) if m_stack else None

        req_el = card.find(class_="requirements")
        m_lvl = _LEVEL_REQ_RE.search(req_el.get_text(" ", strip=True)) if req_el else None
        req_level = int(m_lvl.group(1)) if m_lvl else None

        mod_divs = card.find_all("div", class_=re.compile(r"(explicitMod|implicitMod|enchantMod)"))
        effect_lines: list[str] = []
        slot_ord = 0
        for mdiv in mod_divs:
            line = clean_inline_spacing(mdiv.get_text(" ", strip=True))
            if not line:
                continue
            effect_lines.append(line)

            if category in ("rune", "soul_core", "augment", "essence"):
                sm = _SLOT_PREFIX_RE.match(line)
                if sm:
                    slot_target = _normalize_slot_label(sm.group(1))
                    stat_parsed = parse_single_stat(sm.group(2))
                    eff_kind = "essence_slot" if category == "essence" else "socketable"
                    bundle.socketable_effects.append(
                        SocketableEffectRow(
                            entity_id=eid,
                            game_version=game_version,
                            effect_kind=eff_kind,  # type: ignore[arg-type]
                            slot_target=slot_target,
                            ord=slot_ord,
                            stat_text=stat_parsed.text,
                            min_val=stat_parsed.min_val_1,
                            max_val=stat_parsed.max_val_1,
                        )
                    )
                    slot_ord += 1

        effect_text = " | ".join(effect_lines) if effect_lines else None
        desc_el = card.find("div", class_="fst-italic") or card.find("div", class_="text-muted")
        usage_text = clean_inline_spacing(desc_el.get_text(" ", strip=True)) if desc_el else None

        min_mod_ilvl = _infer_orb_min_ilvl(name, effect_text or "") if category == "orb" else None
        essence_tier = _infer_essence_tier(name) if category == "essence" else None
        forced_mod_tags = _infer_tags_from_text(effect_text or name) if category == "essence" else []
        catalyst_tags = _infer_tags_from_text(effect_text or name) if category == "catalyst" else []
        omen_trigger, omen_scope, omen_rule = (
            _infer_omen_rules(name, effect_text or "") if category == "omen" else (None, None, None)
        )

        bundle.entities.append(
            EntityRow(
                id=eid,
                type="currency",
                poe2db_slug=slug,
                canonical_name=name,
                icon_url=icon_url,
            )
        )
        bundle.currencies.append(
            CurrencyRow(
                entity_id=eid,
                game_version=game_version,
                category=category,
                stack_size=stack_size,
                req_level=req_level,
                effect_text=effect_text,
                usage_text=usage_text,
                min_mod_ilvl=min_mod_ilvl,
                essence_tier=essence_tier,  # type: ignore[arg-type]
                forced_mod_tags=forced_mod_tags,
                omen_trigger_currency=omen_trigger,
                omen_affix_scope=omen_scope,  # type: ignore[arg-type]
                omen_roll_rule=omen_rule,  # type: ignore[arg-type]
                catalyst_tags=catalyst_tags,
                source_id=source_id,
                retrieved_at=source.retrieved_at,
            )
        )

    return bundle


def parse_reforging_recipes(
    html: str,
    source: FetchResult,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    """Parse Reforging Bench 3-to-1 / crafting table rows into ``CraftingRecipeRow``."""
    soup = BeautifulSoup(html, "html.parser")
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
    seen: set[str] = set()
    for idx, tr in enumerate(soup.select("table tbody tr")):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        in_text = clean_inline_spacing(tds[0].get_text(" ", strip=True))
        out_text = clean_inline_spacing(tds[-1].get_text(" ", strip=True))
        if not in_text or not out_text:
            continue
        rid = f"recipe:reforging:{slugify(in_text)[:40]}_{idx}"
        if rid in seen:
            continue
        seen.add(rid)

        out_a = tds[-1].find("a", href=True)
        out_eid = poe2db_entity_id("currency", out_a["href"]) if out_a else None

        in_a = tds[0].find("a", href=True)
        in_eid = poe2db_entity_id("currency", in_a["href"]) if in_a else None
        m_qty = re.search(r"\b(\d+)\s*x\b", in_text, re.IGNORECASE)
        qty = int(m_qty.group(1)) if m_qty else 3

        bundle.crafting_recipes.append(
            CraftingRecipeRow(
                recipe_id=rid,
                game_version=game_version,
                bench_type="reforging",
                output_entity_id=out_eid,
                output_summary=out_text,
                source_id=source_id,
            )
        )
        bundle.crafting_recipe_inputs.append(
            CraftingRecipeInputRow(
                recipe_id=rid,
                game_version=game_version,
                ord=0,
                input_entity_id=in_eid,
                input_filter_desc=in_text,
                quantity=qty,
            )
        )
    return bundle


def collect_all_currencies(
    client: Poe2DbClient,
    game_version: str = GAME_VERSION,
) -> RelationalBundle:
    out = RelationalBundle()
    for slug, cat in CURRENCY_SOURCE_PAGES:
        res = client.fetch(slug)
        out.merge(parse_currency_page(res.html, cat, res, game_version))
    reforge = client.fetch("Reforging_Bench")
    out.merge(parse_reforging_recipes(reforge.html, reforge, game_version))
    return out
