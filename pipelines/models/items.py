"""Pydantic v2 row models for Base Items and Unique Items."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .common import StrictRowModel, VerificationStatus, VersionedRowModel


class BaseItemRow(VersionedRowModel):
    entity_id: str = Field(pattern=r"^base_item:[a-z0-9._-]+$")
    item_class: str = Field(min_length=1)
    attr_archetype: Literal[
        "none",
        "str",
        "dex",
        "int",
        "str_dex",
        "str_int",
        "dex_int",
        "str_dex_int",
    ] = "none"
    mod_pool_tags: list[str] = Field(default_factory=list)
    req_level: int | None = Field(default=None, ge=0)
    req_str: int | None = Field(default=None, ge=0)
    req_dex: int | None = Field(default=None, ge=0)
    req_int: int | None = Field(default=None, ge=0)
    phys_min: int | None = Field(default=None, ge=0)
    phys_max: int | None = Field(default=None, ge=0)
    ele_min: int | None = Field(default=None, ge=0)
    ele_max: int | None = Field(default=None, ge=0)
    crit_chance_pct: float | None = Field(default=None, ge=0)
    aps: float | None = Field(default=None, gt=0)
    weapon_range: float | None = Field(default=None, ge=0)
    reload_time_ms: int | None = Field(default=None, ge=0)
    armour_min: int | None = Field(default=None, ge=0)
    armour_max: int | None = Field(default=None, ge=0)
    evasion_min: int | None = Field(default=None, ge=0)
    evasion_max: int | None = Field(default=None, ge=0)
    es_min: int | None = Field(default=None, ge=0)
    es_max: int | None = Field(default=None, ge=0)
    block_pct: int | None = Field(default=None, ge=0)
    spirit: int | None = Field(default=None, ge=0)
    charm_slots: int | None = Field(default=None, ge=0)
    granted_skill_id: str | None = None
    implicit_lines: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = "pending"
    source_id: str | None = None
    retrieved_at: str | None = None

    @model_validator(mode="after")
    def _validate_bounds(self) -> BaseItemRow:
        for lo_attr, hi_attr in (
            ("phys_min", "phys_max"),
            ("ele_min", "ele_max"),
            ("armour_min", "armour_max"),
            ("evasion_min", "evasion_max"),
            ("es_min", "es_max"),
        ):
            lo = getattr(self, lo_attr)
            hi = getattr(self, hi_attr)
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"{lo_attr} ({lo}) > {hi_attr} ({hi})")
        return self


class UniqueItemRow(VersionedRowModel):
    entity_id: str = Field(pattern=r"^unique_item:[a-z0-9._-]+$")
    base_entity_id: str | None = None
    base_type_name: str | None = None
    item_class: str | None = None
    req_level: int | None = Field(default=None, ge=0)
    is_cultivated: bool = False
    drop_source: str | None = None
    flavour_text: str | None = None
    verification_status: VerificationStatus = "pending"
    source_id: str | None = None
    retrieved_at: str | None = None


class UniqueItemModRow(StrictRowModel):
    entity_id: str = Field(pattern=r"^unique_item:[a-z0-9._-]+$")
    game_version: str
    mod_kind: Literal["implicit", "explicit", "corrupted", "runeforged"]
    ord: int = Field(ge=0)
    template_text: str = Field(min_length=1)
    min_val_1: float | None = None
    max_val_1: float | None = None
    min_val_2: float | None = None
    max_val_2: float | None = None
    keyword_slugs: list[str] = Field(default_factory=list)
