from pipelines.sources.poe2db_corruption import parse_corruption_mods
from pipelines.sources.poe2db_details import parse_gem_detail, parse_unique_detail


GEM_HTML = """
<div class="page">
  <div class="property"><a class="KeywordPopups">AoE</a>, <a class="KeywordPopups">Chaos</a></div>
  <div class="property">Tier: 1</div>
  <div class="property">Level: (1 — 20)</div>
  <div class="property">Cost: (8 — 83) Mana</div>
  <div class="property">Cast Time: 1.00 sec</div>
  <div class="requirements">Requires: Level (1 — 90), (4 — 157) Int</div>
  <div class="explicitMod">Deals (2 — 93.9) Chaos damage per second</div>
  <div class="explicitMod">Spread radius is 1.7 metres</div>
  <div class="explicitMod">movement speed +% final [-70]</div>
  <div class="explicitMod">pvp skill dot attack time override ms [10000]</div>
  <div class="explicitMod">base_chaos_damage_taken_per_minute</div>
  <div class="qualityMod">Contagion targets (0 — 2) additional Enemies</div>
  <div class="secondaryQualityMod">(0 — 50) % more Area of Effect</div>
  <div class="property">Contagion Skin, Arcane</div>
  <div class="property">Cost: 90</div>
  <div class="implicitMod">Your Contagion becomes a blue arcane effect.</div>
</div>
"""


def test_parse_gem_detail() -> None:
    d = parse_gem_detail(GEM_HTML)
    assert d["tags"] == ["AoE", "Chaos"]
    assert "Cost: (8 — 83) Mana" in d["properties"]
    assert "Cost: 90" not in d["properties"]  # MTX skin cost excluded
    assert d["description"] == [
        "Deals (2 — 93.9) Chaos damage per second",
        "Spread radius is 1.7 metres",
    ]
    assert "movement speed +% final [-70]" not in d["description"]
    assert "base_chaos_damage_taken_per_minute" not in d["description"]
    assert d["quality"] == [
        "Contagion targets (0 — 2) additional Enemies",
        "(0 — 50) % more Area of Effect",
    ]
    assert d["level_min"] == 1
    assert d["level_max"] == 90


UNIQUE_HTML = """
<div class="implicitMod">Has (1 — 3) Charm Slots</div>
<div class="implicitMod">(20 — 30) % increased Stun Threshold</div>
<div class="explicitMod">+(40 — 60) to maximum Life</div>
<div class="explicitMod">When you kill a Rare monster, you gain its Modifiers for 60 seconds</div>
<div class="explicitMod">monster is corrupted display [1]</div>
<div class="implicitMod">Your Headhunter becomes a Celestial Effect.</div>
"""


def test_parse_unique_detail_keeps_monster_line() -> None:
    d = parse_unique_detail(UNIQUE_HTML)
    assert d["implicit_mods"] == ["Has (1 — 3) Charm Slots", "(20 — 30) % increased Stun Threshold"]
    assert "When you kill a Rare monster, you gain its Modifiers for 60 seconds" in d["explicit_mods"]
    assert "monster is corrupted display [1]" not in d["explicit_mods"]
    assert not any("becomes" in m for m in d["implicit_mods"])


CORRUPT_HTML = """
<div class="implicitMod">+1 to Level of all Corrupted Skill Gems</div>
<div class="implicitMod">(2 — 4) % increased Chaos Damage for each Corrupted Item Equipped</div>
<div class="implicitMod">+1 to Level of all Corrupted Skill Gems</div>
<div class="implicitMod">All Equipment: When socketed into a Unique item, destroys the item</div>
<div class="implicitMod">Essences near Breaches have 20 % chance to gain</div>
<div class="implicitMod">Grants Skill: Mirror of Refraction</div>
"""


def test_parse_corruption_mods() -> None:
    mods = parse_corruption_mods(CORRUPT_HTML, "https://poe2db.tw/us/Corrupted")
    assert "+1 to Level of all Corrupted Skill Gems" in mods
    assert "(2 — 4) % increased Chaos Damage for each Corrupted Item Equipped" in mods
    assert "Grants Skill: Mirror of Refraction" in mods
    assert not any("destroys the item" in m for m in mods)
    assert not any("Essences" in m for m in mods)
    # deduped
    assert mods.count("+1 to Level of all Corrupted Skill Gems") == 1
