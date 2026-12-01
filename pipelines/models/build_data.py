"""Pydantic v2 row models for Gems, Gem Level Progression, Ascendancies, and Passive Nodes."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import StrictRowModel, VerificationStatus, VersionedRowModel


class GemRow(VersionedRowModel):
    entity_id: str = Field(pattern=r"^gem:[a-z0-9._-]+$")
    gem_kind: Literal["skill", "support", "spirit", "granted"]
    is_meta: bool = False
    is_lineage: bool = False
    color: Literal["red", "green", "blue", "white"] | None = None
    tier: int | None = Field(default=None, ge=0)
    req_level: int | None = Field(default=None, ge=0)
    cast_time_ms: int | None = Field(default=None, ge=0)
    crit_chance_pct: float | None = Field(default=None, ge=0)
    attack_speed_pct: int | None = Field(default=None, ge=0)
    spirit_reservation: int | None = Field(default=None, ge=0)
    mana_cost_text: str | None = None
    tags: list[str] = Field(default_factory=list)
    description_lines: list[str] = Field(default_factory=list)
    quality_lines: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = "pending"
    source_id: str | None = None
    retrieved_at: str | None = None


class GemLevelRow(StrictRowModel):
    entity_id: str = Field(pattern=r"^gem:[a-z0-9._-]+$")
    game_version: str
    level: int = Field(ge=1, le=50)
    req_level: int | None = Field(default=None, ge=0)
    req_str: int | None = Field(default=None, ge=0)
    req_dex: int | None = Field(default=None, ge=0)
    req_int: int | None = Field(default=None, ge=0)
    mana_cost: int | None = Field(default=None, ge=0)
    spirit_cost: int | None = Field(default=None, ge=0)
    cooldown_ms: int | None = Field(default=None, ge=0)
    damage_effectiveness_pct: float | None = Field(default=None, ge=0)
    stat_lines: list[str] = Field(default_factory=list)
    stat_numbers: list[float] = Field(default_factory=list)


class AscendancyClassRow(VersionedRowModel):
    entity_id: str = Field(pattern=r"^ascendancy:[a-z0-9._-]+$")
    base_class: str = Field(min_length=1)
    summary: str | None = None
    source_id: str | None = None


class PassiveNodeRow(VersionedRowModel):
    entity_id: str = Field(pattern=r"^passive:[a-z0-9._-]+$")
    node_kind: Literal[
        "keystone",
        "notable",
        "ascendancy_notable",
        "ascendancy_small",
        "timeless_keystone",
        "timeless_notable",
    ]
    ascendancy_id: str | None = None
    timeless_faction: str | None = None
    stat_lines: list[str] = Field(default_factory=list)
    flavour_or_reminder: str | None = None
    granted_skill_id: str | None = None
    anoint_emotion_ids: list[str] = Field(default_factory=list)
    source_id: str | None = None
