from pipelines.sources.common import build_entity_record
from pipelines.sources.poe2db import FetchResult
from pipelines.sources.poe2db_gems import parse_gem_list
from pipelines.sources.poe2db_items import parse_base_items, parse_unique_items


def _source(hash_hex: str = "a" * 64) -> FetchResult:
    return FetchResult(
        url="https://poe2db.tw/us/test",
        html="",
        content_hash=hash_hex,
        retrieved_at="2026-11-24T00:00:00+00:00",
        cached=False,
    )


GEM_HTML = """
<table><tr>
<td>
  <a class="gem_blue" href="/us/Contagion"><img alt="WitchContagion"></a>
  <td>
    <a class="gem_blue" href="/us/Contagion">Contagion</a>
    (1)
    <div class="gem_tags small">
      <a class="KeywordPopups" data-keyword="Spell">Spell</a>,
      <a class="KeywordPopups" data-keyword="Chaos">Chaos</a>
    </div>
</td>
</tr></table>
"""


def test_parse_gem_list() -> None:
    records = parse_gem_list(GEM_HTML, "skill_gem", _source())
    assert len(records) == 1
    r = records[0]
    assert r["entity_id"] == "skill_gem:contagion"
    assert r["content"]["level_requirement"] == 1
    assert r["content"]["color"] == "blue"
    assert r["content"]["tags"] == ["Spell", "Chaos"]


UNIQUE_HTML = """
<a class="UniqueItem" href="/us/Brynhands_Mark">
  <span class="uniqueName">Brynhand's Mark</span>
  <span class="uniqueTypeLine">Wooden Club</span>
</a>
"""


def test_parse_unique_items() -> None:
    records = parse_unique_items(UNIQUE_HTML, _source())
    assert len(records) == 1
    r = records[0]
    assert r["entity_id"] == "unique_item:brynhands-mark"
    assert r["content"]["base_type"] == "Wooden Club"
    assert r["content"]["url"] == "/us/Brynhands_Mark"


BASE_HTML = """
<div class="d-flex border-top rounded">
  <div class="flex-grow-1 ms-2">
    <a class="whiteitem BodyArmour" href="Rusted_Cuirass">Rusted Cuirass</a>
    <div>
      <div class="property">Armour : 45</div>
      <div class="requirements">Requires: <span class="colourDefault">Level 1</span></div>
      <div class="implicitMod"><span class="mod-value">+(5)</span> to Strength</div>
    </div>
  </div>
</div>
"""


def test_parse_base_items() -> None:
    records = parse_base_items(BASE_HTML, "Body Armour", _source())
    assert len(records) == 1
    r = records[0]
    assert r["entity_id"] == "base_item:rusted-cuirass"
    assert r["content"]["category"] == "Body Armour"
    assert r["content"]["properties"] == ["Armour : 45"]
    assert r["content"]["requirements"] == {"level": 1}
    assert r["content"]["implicit_mods"] == ["+(5) to Strength"]


def test_build_entity_record_shape() -> None:
    rec = build_entity_record("skill_gem", "Contagion", {"tags": []}, _source("b" * 64), "0.5.5e")
    assert rec["source_ids"] == ["source:" + "b" * 64]
    assert rec["game_version"] == "0.5.5e"
    assert rec["verification_status"] == "pending"
