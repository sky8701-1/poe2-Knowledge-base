"""Entity identifier generation and PoE2 item archetype/tag derivation.

Primary rule (v2 relational schema):
- Entities backed by a poe2db page use ``<entity_type>:<poe2db_slug>`` where
  ``poe2db_slug`` comes from the canonical ``/us/<Slug>`` URL path (lowercased,
  preserving underscores/hyphens).
- Deterministic composite slugs are used for sub-entities without standalone pages
  (e.g. ``mod_tier``, ``crafting_recipe``).
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import unquote

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_POE2DB_SAFE_RE = re.compile(r"[^a-z0-9._-]+")
_MULTI_DASH = re.compile(r"-+")
_MULTI_UNDERSCORE = re.compile(r"_+")


def slugify(name: str) -> str:
    """Lowercase, strip diacritics, collapse non-alphanumerics to hyphens."""
    nfkd = unicodedata.normalize("NFKD", name)
    ascii_name = "".join(c for c in nfkd if not unicodedata.combining(c))
    s = ascii_name.lower().replace("'", "").replace("&", " and ")
    s = _SLUG_RE.sub("-", s).strip("-")
    return _MULTI_DASH.sub("-", s)


def entity_id(entity_type: str, name: str) -> str:
    """Return a display-name-derived business ID (fallback when no URL slug exists)."""
    return f"{entity_type}:{slugify(name)}"


def extract_poe2db_slug(href_or_slug: str) -> str:
    """Extract and normalize the page slug from a poe2db href or raw slug.

    Examples:
        ``/us/Expert_Dualstring_Bow`` -> ``expert_dualstring_bow``
        ``https://poe2db.tw/cn/Cast_on_Critical#gem`` -> ``cast_on_critical``
    """
    raw = unquote(href_or_slug.strip())
    raw = raw.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    nfkd = unicodedata.normalize("NFKD", raw)
    ascii_slug = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    cleaned = _POE2DB_SAFE_RE.sub("_", ascii_slug).strip("._-")
    return _MULTI_UNDERSCORE.sub("_", cleaned)


def poe2db_entity_id(
    entity_type: str,
    href_or_slug: str | None,
    fallback_name: str | None = None,
) -> str:
    """Build ``<entity_type>:<poe2db_slug>``, falling back to ``slugify(fallback_name)``."""
    if href_or_slug:
        slug = extract_poe2db_slug(href_or_slug)
        if slug:
            return f"{entity_type}:{slug}"
    if fallback_name:
        return entity_id(entity_type, fallback_name)
    raise ValueError(f"cannot build entity_id for {entity_type!r} without slug or fallback_name")


def normalize_item_class(category: str) -> str:
    """Normalize a display category like ``One Hand Sword`` to ``one_hand_sword``."""
    return slugify(category).replace("-", "_")


def derive_attr_archetype(req_str: int = 0, req_dex: int = 0, req_int: int = 0) -> str:
    """Derive PoE2 attribute defence archetype from Str/Dex/Int requirements."""
    parts: list[str] = []
    if req_str > 0:
        parts.append("str")
    if req_dex > 0:
        parts.append("dex")
    if req_int > 0:
        parts.append("int")
    return "_".join(parts) if parts else "none"


_ARMOUR_SLOTS = frozenset({"body_armour", "helmet", "gloves", "boots", "shield", "buckler", "focus"})
_ONE_HAND_MARTIAL = frozenset(
    {"claw", "dagger", "one_hand_sword", "one_hand_axe", "one_hand_mace", "spear", "flail"}
)
_TWO_HAND_MARTIAL = frozenset(
    {"bow", "two_hand_sword", "two_hand_axe", "two_hand_mace", "quarterstaff", "crossbow"}
)
_CASTER_WEAPONS = frozenset({"wand", "staff", "sceptre"})
_JEWELLERY = frozenset({"amulet", "ring", "belt"})
_FLASKS = frozenset({"life_flask", "mana_flask"})


def derive_mod_pool_tags(item_class: str, attr_archetype: str = "none") -> list[str]:
    """Return ordered modifier-pool spawn tags aligned with poe2db ``spawn_no`` tags."""
    cls = normalize_item_class(item_class)
    tags: list[str] = [cls]

    if cls == "quarterstaff":
        tags.append("warstaff")

    if cls in _ARMOUR_SLOTS:
        if attr_archetype != "none":
            tags.append(f"{attr_archetype}_{cls}")
            tags.append(f"{attr_archetype}_armour")
        if cls in {"shield", "buckler"}:
            tags.append("shield")
        if cls == "focus":
            tags.append("focus")
        tags.append("armour")
    elif cls in _ONE_HAND_MARTIAL:
        tags.extend(["one_hand_weapon", "martial_weapon", "weapon"])
    elif cls in _TWO_HAND_MARTIAL:
        if cls in {"bow", "crossbow"}:
            tags.append("ranged_weapon")
        tags.extend(["two_hand_weapon", "martial_weapon", "weapon"])
    elif cls in _CASTER_WEAPONS:
        hand_tag = "two_hand_weapon" if cls == "staff" else "one_hand_weapon"
        tags.extend([hand_tag, "caster_weapon", "weapon"])
    elif cls in _JEWELLERY:
        tags.append("jewellery")
    elif cls in _FLASKS:
        tags.append("flask")

    tags.append("default")
    return list(dict.fromkeys(tags))
