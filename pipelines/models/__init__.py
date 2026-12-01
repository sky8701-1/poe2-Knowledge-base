"""Strongly-typed Pydantic v2 row models and bundle I/O for the v2 relational pipeline."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from .build_data import AscendancyClassRow, GemLevelRow, GemRow, PassiveNodeRow
from .common import AliasRecord, EntityRelationRow, EntityRow, SourceRecord
from .crafting import (
    CraftingRecipeInputRow,
    CraftingRecipeRow,
    CurrencyRow,
    SocketableEffectRow,
)
from .items import BaseItemRow, UniqueItemModRow, UniqueItemRow
from .modifiers import ModGroupRow, ModSpawnWeightRow, ModTierRow, ModTierStatRow

BUNDLE_TABLES: dict[str, type[BaseModel]] = {
    "sources": SourceRecord,
    "entities": EntityRow,
    "relations": EntityRelationRow,
    "aliases": AliasRecord,
    "base_items": BaseItemRow,
    "unique_items": UniqueItemRow,
    "unique_item_mods": UniqueItemModRow,
    "mod_groups": ModGroupRow,
    "mod_tiers": ModTierRow,
    "mod_tier_stats": ModTierStatRow,
    "mod_spawn_weights": ModSpawnWeightRow,
    "currencies": CurrencyRow,
    "socketable_effects": SocketableEffectRow,
    "crafting_recipes": CraftingRecipeRow,
    "crafting_recipe_inputs": CraftingRecipeInputRow,
    "gems": GemRow,
    "gem_levels": GemLevelRow,
    "ascendancies": AscendancyClassRow,
    "passives": PassiveNodeRow,
}


@dataclass
class RelationalBundle:
    """In-memory typed dataset matching the v2 relational tables."""

    sources: list[SourceRecord] = field(default_factory=list)
    entities: list[EntityRow] = field(default_factory=list)
    relations: list[EntityRelationRow] = field(default_factory=list)
    aliases: list[AliasRecord] = field(default_factory=list)
    base_items: list[BaseItemRow] = field(default_factory=list)
    unique_items: list[UniqueItemRow] = field(default_factory=list)
    unique_item_mods: list[UniqueItemModRow] = field(default_factory=list)
    mod_groups: list[ModGroupRow] = field(default_factory=list)
    mod_tiers: list[ModTierRow] = field(default_factory=list)
    mod_tier_stats: list[ModTierStatRow] = field(default_factory=list)
    mod_spawn_weights: list[ModSpawnWeightRow] = field(default_factory=list)
    currencies: list[CurrencyRow] = field(default_factory=list)
    socketable_effects: list[SocketableEffectRow] = field(default_factory=list)
    crafting_recipes: list[CraftingRecipeRow] = field(default_factory=list)
    crafting_recipe_inputs: list[CraftingRecipeInputRow] = field(default_factory=list)
    gems: list[GemRow] = field(default_factory=list)
    gem_levels: list[GemLevelRow] = field(default_factory=list)
    ascendancies: list[AscendancyClassRow] = field(default_factory=list)
    passives: list[PassiveNodeRow] = field(default_factory=list)

    def merge(self, other: RelationalBundle) -> None:
        for attr in BUNDLE_TABLES:
            getattr(self, attr).extend(getattr(other, attr))

    def save_dir(self, out_dir: Path) -> dict[str, int]:
        out_dir.mkdir(parents=True, exist_ok=True)
        counts: dict[str, int] = {}
        for name in BUNDLE_TABLES:
            rows: list[BaseModel] = getattr(self, name)
            counts[name] = len(rows)
            if not rows:
                continue
            p = out_dir / f"{name}.jsonl"
            with p.open("w", encoding="utf-8") as f:
                for row in rows:
                    f.write(row.model_dump_json() + "\n")
        return counts

    @classmethod
    def load_dir(cls, data_dir: Path) -> RelationalBundle:
        bundle = cls()
        for name, model_cls in BUNDLE_TABLES.items():
            p = data_dir / f"{name}.jsonl"
            if not p.exists():
                continue
            target_list = getattr(bundle, name)
            with p.open(encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        target_list.append(model_cls.model_validate(json.loads(line)))
        return bundle


__all__ = [
    "BUNDLE_TABLES",
    "AliasRecord",
    "AscendancyClassRow",
    "BaseItemRow",
    "CraftingRecipeInputRow",
    "CraftingRecipeRow",
    "CurrencyRow",
    "EntityRelationRow",
    "EntityRow",
    "GemLevelRow",
    "GemRow",
    "ModGroupRow",
    "ModSpawnWeightRow",
    "ModTierRow",
    "ModTierStatRow",
    "PassiveNodeRow",
    "RelationalBundle",
    "SocketableEffectRow",
    "SourceRecord",
    "UniqueItemModRow",
    "UniqueItemRow",
]
