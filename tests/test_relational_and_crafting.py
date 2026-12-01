"""End-to-end tests for v2 relational schema, collectors, idempotent ingestion, and crafting engine."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from app.db import entity, metadata, set_engine
from app.domain.identifiers import (
    derive_attr_archetype,
    derive_mod_pool_tags,
    extract_poe2db_slug,
    poe2db_entity_id,
)
from app.main import app
from pipelines.collectors.aliases_zh import parse_cn_list_aliases
from pipelines.collectors.base_items import parse_base_item_page
from pipelines.collectors.build_data import (
    enrich_gem_with_detail_html,
    parse_gem_level_table,
    parse_gem_list_and_merge,
)
from pipelines.collectors.currencies import parse_currency_page
from pipelines.collectors.modifiers import parse_mods_view_page
from pipelines.models import AliasRecord, RelationalBundle
from pipelines.publish.documents import import_documents
from pipelines.publish.ingest_relational import activate_release, import_bundle
from pipelines.sources.poe2db import FetchResult


def _src(slug: str = "Wands", chash: str = "1" * 64) -> FetchResult:
    return FetchResult(
        url=f"https://poe2db.tw/us/{slug}",
        html="",
        content_hash=chash,
        retrieved_at="2026-11-30T08:00:00+00:00",
        cached=False,
    )


def test_poe2db_slug_and_archetype_derivation() -> None:
    assert extract_poe2db_slug("/us/Expert_Dualstring_Bow") == "expert_dualstring_bow"
    assert poe2db_entity_id("base_item", "/cn/Withered_Wand") == "base_item:withered_wand"
    assert derive_attr_archetype(45, 0, 45) == "str_int"
    tags = derive_mod_pool_tags("Body Armour", "str_int")
    assert "str_int_body_armour" in tags
    assert "str_int_armour" in tags
    assert "armour" in tags
    q_tags = derive_mod_pool_tags("Quarterstaff", "none")
    assert "warstaff" in q_tags


WAND_BASE_HTML = """
<div class="d-flex border-top rounded">
  <div class="flex-shrink-0">
    <a class="whiteitem Wand" href="Attuned_Wand">
      <img src="https://cdn.poe2db.tw/wand.webp"/>
    </a>
  </div>
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem Wand" href="Attuned_Wand">Attuned Wand</a>
    <div>
      <div class="requirements">Requires: Level 45, 81 Int</div>
      <div class="implicitMod">
        Grants Skill: <a class="gem_blue" href="/us/Mana_Drain">Mana Drain</a>
      </div>
    </div>
  </div>
</div>
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem BodyArmour" href="Templar_Vestments">Templar Vestments</a>
    <div class="property">Armour : 120</div>
    <div class="property">Energy Shield : 55</div>
    <div class="requirements">Requires: Level 50, 42 Str, 42 Int</div>
  </div>
</div>
"""


def _build_mods_view_html() -> str:
    payload = {
        "baseitem": {"href": "Wands", "cn": "Wand"},
        "config": {"normal": {"title": "Base"}},
        "normal": [
            {
                "Name": "Apprentice's",
                "Level": "10",
                "ModGenerationTypeID": "1",
                "ModFamilyList": ["SpellDamage"],
                "DropChance": "1000",
                "str": "<span class='mod-value'>(15<span class=\"ndash\">—</span>29)</span>% increased <a data-keyword=\"Spell\" href=\"Spells\" class=\"KeywordPopups\">Spell</a> Damage",
                "fossil_no": ["caster_damage", "damage", "caster"],
                "mod_no": ['<span data-tag="damage">Damage</span>', '<span data-tag="caster">Caster</span>'],
                "hover": "?s=Data%5CMods%2FSpellDamage1",
            },
            {
                "Name": "Runic",
                "Level": "80",
                "ModGenerationTypeID": "1",
                "ModFamilyList": ["SpellDamage"],
                "DropChance": "250",
                "str": "<span class='mod-value'>(90<span class=\"ndash\">—</span>109)</span>% increased <a data-keyword=\"Spell\" href=\"Spells\" class=\"KeywordPopups\">Spell</a> Damage",
                "fossil_no": ["caster_damage", "damage", "caster"],
                "mod_no": ['<span data-tag="damage">Damage</span>', '<span data-tag="caster">Caster</span>'],
                "hover": "?s=Data%5CMods%2FSpellDamage7",
            },
            {
                "Name": "Arcing",
                "Level": "55",
                "ModGenerationTypeID": "1",
                "ModFamilyList": ["AddedSpellLightningDamage"],
                "DropChance": "500",
                "str": "Adds <span class='mod-value'>(10<span class=\"ndash\">—</span>16)</span> to <span class='mod-value'>(48<span class=\"ndash\">—</span>62)</span> <a data-keyword=\"Lightning\" href=\"Lightning_Damage\" class=\"KeywordPopups\">Lightning</a> Damage to Spells",
                "fossil_no": ["damage", "elemental", "lightning", "caster"],
                "mod_no": ['<span data-tag="lightning">Lightning</span>', '<span data-tag="caster">Caster</span>'],
                "hover": "?s=Data%5CMods%2FSpellAddedLightning4",
            },
            {
                "Name": "Heavy",
                "Level": "20",
                "ModGenerationTypeID": "1",
                "ModFamilyList": ["LocalPhysicalDamagePercent"],
                "DropChance": "1000",
                "str": "<span class='mod-value'>(40<span class=\"ndash\">—</span>59)</span>% increased Physical Damage",
                "fossil_no": ["damage", "physical", "attack"],
                "mod_no": ['<span data-tag="physical">Physical</span>', '<span data-tag="attack">Attack</span>'],
                "hover": "?s=Data%5CMods%2FLocalPhys2",
            },
            {
                "Name": "of Skill",
                "Level": "15",
                "ModGenerationTypeID": "2",
                "ModFamilyList": ["CastSpeed"],
                "DropChance": "750",
                "str": "<span class='mod-value'>(8<span class=\"ndash\">—</span>12)</span>% increased Cast Speed",
                "fossil_no": ["caster", "speed"],
                "mod_no": ['<span data-tag="caster">Caster</span>', '<span data-tag="speed">Speed</span>'],
                "hover": "?s=Data%5CMods%2FCastSpeed2",
            },
        ],
        "corruption_upgrade": [
            {
                "Level": "1",
                "ModFamilyList": ["CorruptSpellLevel"],
                "ModGenerationTypeID": "3",
                "DropChance": 100,
                "str": "<span class='mod-value'>+1</span> to Level of all Spell Skill Gems",
                "fossil_no": ["caster", "gem"],
            }
        ],
        "socketable": [
            {
                "Name": '<a class="whiteitem SoulCore" href="Storm_Rune">Storm Rune</a>',
                "str": "Gain <span class='mod-value'>8</span>% of Damage as Extra Lightning Damage",
            }
        ],
    }
    return f"<script>$(function() {{ new ModsView({json.dumps(payload)}); }});</script>"


CURRENCY_HTML = """
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="item_currency StackableCurrency" href="Greater_Exalted_Orb">Greater Exalted Orb</a>
    <div>Stack Size: 1 / 20</div>
    <div class="explicitMod">Augments a Rare item with a new random modifier with minimum modifier level 35</div>
  </div>
</div>
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem Omen" href="Omen_of_Sinistral_Exaltation">Omen of Sinistral Exaltation</a>
    <div>Stack Size: 1 / 10</div>
    <div class="explicitMod">While active, your next Exalted Orb will add only Prefix modifiers</div>
  </div>
</div>
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem Omen" href="Omen_of_Homogenising_Exaltation">Omen of Homogenising Exaltation</a>
    <div>Stack Size: 1 / 10</div>
    <div class="explicitMod">While active, your next Exalted Orb will add a modifier of the same type as existing modifiers</div>
  </div>
</div>
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem Omen" href="Omen_of_Whittling">Omen of Whittling</a>
    <div>Stack Size: 1 / 10</div>
    <div class="explicitMod">While active, your next Chaos Orb removes the lowest level modifier</div>
  </div>
</div>
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem SoulCore" href="Storm_Rune">Storm Rune</a>
    <div>Stack Size: 1 / 10</div>
    <div class="requirements">Requires: Level 15</div>
    <div class="explicitMod">Martial Weapon: Adds 1 to 20 Lightning Damage</div>
    <div class="explicitMod">Armour: +12% to Lightning Resistance</div>
  </div>
</div>
"""

CN_WAND_HTML = """
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem Wand" href="/cn/Attuned_Wand">调谐法杖</a>
  </div>
</div>
"""

GEM_DETAIL_HTML = """
<div class="page">
  <div class="property"><a class="KeywordPopups">Spell</a>, <a class="KeywordPopups">Lightning</a></div>
  <div class="property">Tier: 5</div>
  <div class="property">Cost: (12 — 95) Mana</div>
  <div class="property">Cast Time: 1.10 sec</div>
  <div class="property">Critical Hit Chance: 9.00%</div>
  <div class="explicitMod">Chains (2 — 6) times</div>
  <div class="qualityMod">(0 — 10)% more Chains</div>
  <table>
    <thead><tr><th>Level</th><th>Requires</th><th>Int</th><th>Mana</th><th>Chains</th></tr></thead>
    <tbody>
      <tr><td>1</td><td>14</td><td>34</td><td>12</td><td>2</td></tr>
      <tr><td>20</td><td>90</td><td>205</td><td>95</td><td>6</td></tr>
    </tbody>
  </table>
  <h5 class="card-header">Recommended Support Gems /2</h5>
  <div><a class="gem_blue" href="/us/Chain">Chain</a></div>
</div>
"""


def test_gem_dual_list_dedup_and_level_table() -> None:
    skill_html = '<a class="gem_blue" href="/us/Cast_on_Critical">Cast on Critical</a> (8) <div class="gem_tags"><a class="KeywordPopups">Spell</a></div>'
    spirit_html = '<a class="gem_blue" href="/us/Cast_on_Critical">Cast on Critical</a> (8) <div class="gem_tags"><a class="KeywordPopups">Meta</a></div>'
    bundle, _ = parse_gem_list_and_merge(
        [("skill", FetchResult("https://poe2db.tw/us/Skill_Gems", skill_html, "a" * 64, "2026-11-30T00:00:00+00:00", False)),
         ("spirit", FetchResult("https://poe2db.tw/us/Spirit_Gems", spirit_html, "b" * 64, "2026-11-30T00:00:00+00:00", False))]
    )
    assert len(bundle.gems) == 1
    assert bundle.gems[0].entity_id == "gem:cast_on_critical"
    assert bundle.gems[0].gem_kind == "spirit"
    assert bundle.gems[0].is_meta is True

    lvls = parse_gem_level_table(GEM_DETAIL_HTML, "gem:arc")
    assert len(lvls) == 2
    assert lvls[0].level == 1 and lvls[0].mana_cost == 12
    assert lvls[1].level == 20 and lvls[1].req_level == 90

    g_updated, lvls2, rels = enrich_gem_with_detail_html(bundle.gems[0], GEM_DETAIL_HTML, _src("Arc", "c" * 64))
    assert g_updated.cast_time_ms == 1100
    assert g_updated.crit_chance_pct == 9.0
    assert len(lvls2) == 2
    assert any(r.rel_type == "recommended_support" and r.to_id == "gem:chain" for r in rels)


def test_end_to_end_relational_ingest_idempotency_and_crafting_api(tmp_path: Path) -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    metadata.create_all(bind=engine)
    set_engine(engine)

    try:
        bundle = RelationalBundle()
        bundle.merge(parse_base_item_page(WAND_BASE_HTML, "Wand", _src("Wands", "1" * 64)))
        bundle.merge(parse_mods_view_page(_build_mods_view_html(), "wand", "item", _src("Wands", "2" * 64)))
        bundle.merge(parse_currency_page(CURRENCY_HTML, "orb", _src("Currency", "3" * 64)))
        bundle.merge(parse_cn_list_aliases(CN_WAND_HTML, "base_item", _src("cn_Wands", "4" * 64)))

        # Round-trip save & load through Pydantic v2 JSONL validation
        bundle.save_dir(tmp_path)
        reloaded = RelationalBundle.load_dir(tmp_path)

        # Import twice to verify strict idempotency (especially zh-CN aliases!)
        import_bundle(engine, reloaded, "0.5.5e", league="Runes of Aldur")
        import_bundle(
            engine,
            RelationalBundle(
                aliases=[AliasRecord(entity_id="base_item:attuned_wand", name_zh="调谐法杖", aliases=["调谐法杖", "法杖基底"])]
            ),
            "0.5.5e",
            league="Runes of Aldur",
        )
        import_bundle(engine, reloaded, "0.5.5e", league="Runes of Aldur")
        import_documents(engine)
        activate_release(engine, "0.5.5e")

        with engine.connect() as conn:
            wand_ent = conn.execute(select(entity).where(entity.c.id == "base_item:attuned_wand")).mappings().one()
            assert wand_ent["name_zh"] == "调谐法杖"
            # No duplicate alias buildup across 3 imports!
            assert wand_ent["aliases"] == ["法杖基底", "调谐法杖"]

        client = TestClient(app)

        # 1. Bilingual search & typed entity lookup
        s_resp = client.get("/v1/search", params={"q": "调谐法杖"})
        assert s_resp.status_code == 200
        assert s_resp.json()["results"][0]["entity_id"] == "base_item:attuned_wand"

        e_resp = client.get("/v1/entities/base_item/attuned_wand")
        assert e_resp.status_code == 200
        edata = e_resp.json()
        assert edata["data"]["req_int"] == 81
        assert edata["data"]["granted_skill_id"] == "gem:mana_drain"
        assert any(r["rel_type"] == "grants_skill" for r in edata["relations"])

        # 2. Document search (knowledge/mechanics/bleeding.md imported!)
        d_resp = client.get("/v1/docs/search", params={"q": "Bleeding Aggravated"})
        assert d_resp.status_code == 200
        assert any(r["slug"] == "bleeding" for r in d_resp.json()["results"])

        # 3. Mod-pool calculation at ilvl 75 on Attuned Wand
        # Runic (ilvl 80, T1) should NOT be rollable at ilvl 75, while T1 threshold is still reported as 80!
        pool_resp = client.get(
            "/v1/crafting/mod-pool",
            params={"base_item": "attuned_wand", "ilvl": 75, "affix_type": "prefix", "tags": "caster"},
        )
        assert pool_resp.status_code == 200
        pdata = pool_resp.json()
        assert pdata["total_tiers"] == 2  # Apprentice's (ilvl 10, w=1000) + Arcing (ilvl 55, w=500)
        by_name = {t["affix_name"]: t for t in pdata["tiers"]}
        assert "Runic" not in by_name
        assert by_name["Apprentice's"]["t1_req_ilvl"] == 80
        assert by_name["Arcing"]["stats"][0]["min_val_1"] == 10.0
        assert by_name["Arcing"]["stats"][0]["max_val_2"] == 62.0
        # Prefix total pool has Apprentice's(1000) + Arcing(500) + Heavy(1000) = 2500
        assert pdata["affix_pool_weights"]["prefix"] == 2500
        assert by_name["Arcing"]["affix_pool_prob_pct"] == 20.0

        # 4. Simulate Crafting Step:
        # Greater Exalted Orb (min_mod_ilvl=35) + Sinistral (prefix only) + Homogenising (matching ['caster'])
        # on an ilvl 82 wand that ALREADY has AddedSpellLightningDamage -> only Runic (ilvl 80) remains!
        sim_resp = client.post(
            "/v1/crafting/simulate-step",
            json={
                "base_item_id": "base_item:attuned_wand",
                "ilvl": 82,
                "currency_id": "currency:greater_exalted_orb",
                "omen_ids": [
                    "currency:omen_of_sinistral_exaltation",
                    "currency:omen_of_homogenising_exaltation",
                ],
                "existing_mod_ids": ["mod:item:prefix:spelladdedlightning4"],
                "target_tags": ["caster"],
            },
        )
        assert sim_resp.status_code == 200
        sdata = sim_resp.json()
        assert sdata["candidate_count"] == 1
        assert sdata["candidates"][0]["affix_name"] == "Runic"
        assert sdata["candidates"][0]["step_prob_pct"] == 100.0
        assert sdata["target_hit_probability_pct"] == 100.0

        # 5. Simulate Omen of Whittling + Chaos Orb: deterministically identifies lowest-ilvl mod
        whit_resp = client.post(
            "/v1/crafting/simulate-step",
            json={
                "base_item_id": "base_item:attuned_wand",
                "ilvl": 82,
                "currency_id": "currency:chaos_orb",
                "omen_ids": ["currency:omen_of_whittling"],
                "existing_mod_ids": [
                    "mod:item:prefix:spelldamage7",       # ilvl 80
                    "mod:item:suffix:castspeed2",         # ilvl 15 (lowest!)
                ],
            },
        )
        assert whit_resp.status_code == 200
        wdata = whit_resp.json()
        assert wdata["whittling_removed_mod"]["mod_id"] == "mod:item:suffix:castspeed2"
        assert wdata["whittling_removed_mod"]["req_ilvl"] == 15
    finally:
        set_engine(None)
