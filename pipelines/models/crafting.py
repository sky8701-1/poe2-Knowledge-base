"""Pydantic v2 row models for Crafting Currencies, Essences, Omens, Runes, and Recipes."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import StrictRowModel, VerificationStatus, VersionedRowModel

CurrencyCategory = Literal[
    "orb",
    "essence",
    "omen",
    "rune",
    "soul_core",
    "augment",
    "catalyst",
    "liquid_emotion",
    "splinter",
]


class CurrencyRow(VersionedRowModel):
    entity_id: str = Field(pattern=r"^currency:[a-z0-9._-]+$")
    category: CurrencyCategory
    stack_size: int | None = Field(default=None, ge=1)
    req_level: int | None = Field(default=None, ge=0)
    effect_text: str | None = None
    usage_text: str | None = None
    min_mod_ilvl: int | None = Field(default=None, ge=0)
    essence_tier: Literal["lesser", "normal", "greater", "perfect", "corrupted"] | None = None
    forced_mod_tags: list[str] = Field(default_factory=list)
    omen_trigger_currency: str | None = None
    omen_affix_scope: Literal["any", "prefix", "suffix"] | None = None
    omen_roll_rule: Literal["standard", "lowest_ilvl", "matching_tags", "double_action"] | None = None
    catalyst_tags: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = "pending"
    source_id: str | None = None
    retrieved_at: str | None = None


class SocketableEffectRow(StrictRowModel):
    entity_id: str = Field(pattern=r"^currency:[a-z0-9._-]+$")
    game_version: str
    effect_kind: Literal["socketable", "bonded", "essence_slot"] = "socketable"
    slot_target: str = Field(min_length=1)
    ord: int = Field(default=0, ge=0)
    stat_text: str = Field(min_length=1)
    min_val: float | None = None
    max_val: float | None = None


class CraftingRecipeRow(VersionedRowModel):
    recipe_id: str = Field(min_length=1)
    bench_type: Literal["reforging", "unique_runeforging", "instilling"]
    output_entity_id: str | None = None
    output_summary: str = Field(min_length=1)
    source_id: str | None = None


class CraftingRecipeInputRow(StrictRowModel):
    recipe_id: str = Field(min_length=1)
    game_version: str
    ord: int = Field(ge=0)
    input_entity_id: str | None = None
    input_filter_desc: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)
