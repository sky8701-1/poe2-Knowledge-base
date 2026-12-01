"""Pydantic v2 row models for the 4-table Modifier Pool engine."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .common import StrictRowModel, VersionedRowModel

ModDomain = Literal["item", "flask", "charm", "jewel", "waystone", "tablet", "strongbox"]
AffixType = Literal[
    "prefix",
    "suffix",
    "corrupted_implicit",
    "desecrated_prefix",
    "desecrated_suffix",
    "essence",
]


class ModGroupRow(VersionedRowModel):
    group_id: str = Field(min_length=1)
    domain: ModDomain = "item"
    affix_type: AffixType
    exclusion_family: str | None = None
    mod_tags: list[str] = Field(default_factory=list)
    stat_summary: str | None = None


class ModTierRow(VersionedRowModel):
    mod_id: str = Field(min_length=1)
    group_id: str = Field(min_length=1)
    code: str | None = None
    affix_name: str | None = None
    tier_num: int = Field(default=1, ge=1)
    tier_rank: int = Field(default=1, ge=1)
    req_ilvl: int = Field(default=1, ge=0)
    source_id: str | None = None


class ModTierStatRow(StrictRowModel):
    mod_id: str = Field(min_length=1)
    game_version: str
    ord: int = Field(ge=0)
    stat_template: str = Field(min_length=1)
    min_val_1: float | None = None
    max_val_1: float | None = None
    min_val_2: float | None = None
    max_val_2: float | None = None
    keyword_slugs: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_ranges(self) -> ModTierStatRow:
        if self.min_val_1 is not None and self.max_val_1 is not None and self.min_val_1 > self.max_val_1:
            raise ValueError(f"min_val_1 ({self.min_val_1}) > max_val_1 ({self.max_val_1})")
        if self.min_val_2 is not None and self.max_val_2 is not None and self.min_val_2 > self.max_val_2:
            raise ValueError(f"min_val_2 ({self.min_val_2}) > max_val_2 ({self.max_val_2})")
        return self


class ModSpawnWeightRow(StrictRowModel):
    mod_id: str = Field(min_length=1)
    game_version: str
    target_tag: str = Field(min_length=1)
    weight: int = Field(ge=0)
