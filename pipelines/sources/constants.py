"""poe2db source constants: page slugs and entity-type mapping."""

from __future__ import annotations

GAME_VERSION = "0.5.5e"

GEM_PAGES: list[tuple[str, str]] = [
    ("Skill_Gems", "skill_gem"),
    ("Support_Gems", "support_gem"),
    ("Spirit_Gems", "spirit_gem"),
]

# Base item category pages (relative slugs on poe2db; resolved as /us/<slug>).
BASE_ITEM_PAGES: list[tuple[str, str]] = [
    ("Claws", "Claw"),
    ("Daggers", "Dagger"),
    ("Wands", "Wand"),
    ("One_Hand_Swords", "One Hand Sword"),
    ("One_Hand_Axes", "One Hand Axe"),
    ("One_Hand_Maces", "One Hand Mace"),
    ("Sceptres", "Sceptre"),
    ("Spears", "Spear"),
    ("Flails", "Flail"),
    ("Bows", "Bow"),
    ("Staves", "Staff"),
    ("Two_Hand_Swords", "Two Hand Sword"),
    ("Two_Hand_Axes", "Two Hand Axe"),
    ("Two_Hand_Maces", "Two Hand Mace"),
    ("Quarterstaves", "Quarterstaff"),
    ("Crossbows", "Crossbow"),
    ("Traps", "Trap"),
    ("Quivers", "Quiver"),
    ("Shields", "Shield"),
    ("Bucklers", "Buckler"),
    ("Foci", "Focus"),
    ("Gloves", "Gloves"),
    ("Boots", "Boots"),
    ("Body_Armours", "Body Armour"),
    ("Helmets", "Helmet"),
    ("Amulets", "Amulet"),
    ("Rings", "Ring"),
    ("Belts", "Belt"),
    ("Life_Flasks", "Life Flask"),
    ("Mana_Flasks", "Mana Flask"),
    ("Charms", "Charm"),
]

PATCH_NOTE_SLUGS: list[str] = ["Version_0.5.5e"]

UNIQUE_ITEM_SLUG = "Unique_item"

# Core mechanic/keyword pages whose ``og:description`` carries the mechanic prose.
MECHANIC_SLUGS: list[str] = [
    "Armour", "Evasion", "Energy_Shield", "Accuracy", "Attributes",
    "Strength", "Dexterity", "Intelligence",
    "Ailments", "Ignite", "Bleeding", "Poison", "Shock", "Freeze", "Chill", "Stun",
    "Critical_Hits", "Damage_Conversion", "Damage_Types", "Leech", "Block", "Charges",
    "Auras", "Spirit", "Resistances", "Elemental_Resistances", "Chaos_Resistance",
    "Quality", "Mana", "Life",
]
