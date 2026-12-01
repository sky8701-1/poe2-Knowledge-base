"""Relational database schema (SQLAlchemy Core) and connection helpers.

Architecture (v2):
- Global directory spine: ``entity`` + ``entity_relation`` + ``release``/``release_state`` + ``source``
- Phase A (Crafting & Items): ``base_item_revision``, ``unique_item_revision``, ``unique_item_mod``,
  ``mod_group``, ``mod_tier``, ``mod_tier_stat``, ``mod_spawn_weight``,
  ``currency_revision``, ``socketable_effect``, ``crafting_recipe``, ``crafting_recipe_input``
- Phase B (Gems & Passives): ``gem_revision``, ``gem_level``, ``ascendancy_class``, ``passive_node``
- Documents & Evidence: ``document``, ``document_chunk``, ``evidence``

``TextArray`` and ``FloatArray`` use native ``ARRAY`` on PostgreSQL and fall back to ``JSON``
on SQLite so integration tests run against real relational SQL without external daemons.
"""

from __future__ import annotations

import os

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.dialects.postgresql import ARRAY, TIMESTAMP
from sqlalchemy.engine import Engine

metadata = MetaData()

# Native PostgreSQL types with portable SQLite fallback for local dev/testing.
TextArray = JSON().with_variant(ARRAY(Text), "postgresql")
FloatArray = JSON().with_variant(ARRAY(Float), "postgresql")
TzTimestamp = DateTime(timezone=True).with_variant(TIMESTAMP(timezone=True), "postgresql")

# ---------------------------------------------------------------------------
# Module 1: Spine, Versioning, Provenance & Documents
# ---------------------------------------------------------------------------

release = Table(
    "release",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("game_version", Text, nullable=False, unique=True),
    Column("league", Text, nullable=True),
    Column("status", Text, nullable=False, server_default="draft"),
    Column("index_batch", Text, nullable=True),
    Column("published_at", TzTimestamp, nullable=True),
)

release_state = Table(
    "release_state",
    metadata,
    Column("id", SmallInteger, primary_key=True, default=1),
    Column(
        "current_game_version",
        Text,
        ForeignKey("release.game_version", ondelete="RESTRICT"),
        nullable=False,
    ),
)

source = Table(
    "source",
    metadata,
    Column("id", Text, primary_key=True),
    Column("url", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("license", Text, nullable=True),
    Column("retrieved_at", TzTimestamp, nullable=False),
    Column("content_hash", Text, nullable=False),
)

entity = Table(
    "entity",
    metadata,
    Column("id", Text, primary_key=True),
    Column("type", Text, nullable=False),
    Column("poe2db_slug", Text, nullable=True),
    Column("canonical_name", Text, nullable=False),
    Column("name_zh", Text, nullable=True),
    Column("aliases", TextArray, nullable=False, default=list),
    Column("icon_url", Text, nullable=True),
)

entity_relation = Table(
    "entity_relation",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("game_version", Text, nullable=False),
    Column("from_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), nullable=False),
    Column("rel_type", Text, nullable=False),
    Column("to_id", Text, nullable=False),
    Column("ord", SmallInteger, nullable=False, default=0),
    Column("note", Text, nullable=True),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
    UniqueConstraint(
        "game_version",
        "from_id",
        "rel_type",
        "to_id",
        name="uq_entity_relation_edge",
    ),
)

evidence = Table(
    "evidence",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("target_type", Text, nullable=True),
    Column("target_id", Text, nullable=True),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
    Column("locator", Text, nullable=True),
    Column("quote", Text, nullable=True),
    Column("game_version", Text, nullable=True),
)

document = Table(
    "document",
    metadata,
    Column("id", Text, primary_key=True),
    Column("slug", Text, nullable=False),
    Column("lang", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("game_version", Text, nullable=False),
    Column("path", Text, nullable=False),
    Column("sha256", Text, nullable=False),
    Column("title", Text, nullable=True),
)

document_chunk = Table(
    "document_chunk",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("document_id", Text, ForeignKey("document.id", ondelete="CASCADE"), nullable=False),
    Column("ord", Integer, nullable=False),
    Column("heading", Text, nullable=True),
    Column("text", Text, nullable=False),
    Column("game_version", Text, nullable=False),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
)

# ---------------------------------------------------------------------------
# Module 2 (Phase A): Items, Modifier Pools & Crafting Rules
# ---------------------------------------------------------------------------

base_item_revision = Table(
    "base_item_revision",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("item_class", Text, nullable=False),
    Column("attr_archetype", Text, nullable=False, default="none"),
    Column("mod_pool_tags", TextArray, nullable=False, default=list),
    Column("req_level", SmallInteger, nullable=True),
    Column("req_str", SmallInteger, nullable=True),
    Column("req_dex", SmallInteger, nullable=True),
    Column("req_int", SmallInteger, nullable=True),
    # Weapon stats
    Column("phys_min", Integer, nullable=True),
    Column("phys_max", Integer, nullable=True),
    Column("ele_min", Integer, nullable=True),
    Column("ele_max", Integer, nullable=True),
    Column("crit_chance_pct", Numeric(6, 2), nullable=True),
    Column("aps", Numeric(5, 2), nullable=True),
    Column("weapon_range", Numeric(5, 2), nullable=True),
    Column("reload_time_ms", Integer, nullable=True),
    # Armour / offhand / utility stats
    Column("armour_min", Integer, nullable=True),
    Column("armour_max", Integer, nullable=True),
    Column("evasion_min", Integer, nullable=True),
    Column("evasion_max", Integer, nullable=True),
    Column("es_min", Integer, nullable=True),
    Column("es_max", Integer, nullable=True),
    Column("block_pct", SmallInteger, nullable=True),
    Column("spirit", SmallInteger, nullable=True),
    Column("charm_slots", SmallInteger, nullable=True),
    # Granted skill & implicits
    Column("granted_skill_id", Text, nullable=True),
    Column("implicit_lines", TextArray, nullable=False, default=list),
    Column("verification_status", Text, nullable=False, default="pending"),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
    Column("retrieved_at", TzTimestamp, nullable=True),
)

unique_item_revision = Table(
    "unique_item_revision",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("base_entity_id", Text, nullable=True),
    Column("base_type_name", Text, nullable=True),
    Column("item_class", Text, nullable=True),
    Column("req_level", SmallInteger, nullable=True),
    Column("is_cultivated", Boolean, nullable=False, default=False),
    Column("drop_source", Text, nullable=True),
    Column("flavour_text", Text, nullable=True),
    Column("verification_status", Text, nullable=False, default="pending"),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
    Column("retrieved_at", TzTimestamp, nullable=True),
)

unique_item_mod = Table(
    "unique_item_mod",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("mod_kind", Text, primary_key=True),  # implicit | explicit | corrupted | runeforged
    Column("ord", SmallInteger, primary_key=True),
    Column("template_text", Text, nullable=False),
    Column("min_val_1", Numeric(12, 4), nullable=True),
    Column("max_val_1", Numeric(12, 4), nullable=True),
    Column("min_val_2", Numeric(12, 4), nullable=True),
    Column("max_val_2", Numeric(12, 4), nullable=True),
    Column("keyword_slugs", TextArray, nullable=False, default=list),
)

mod_group = Table(
    "mod_group",
    metadata,
    Column("group_id", Text, primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("domain", Text, nullable=False),  # item | flask | charm | jewel | waystone | tablet | strongbox
    Column("affix_type", Text, nullable=False),  # prefix | suffix | corrupted_implicit | desecrated_prefix | desecrated_suffix | essence
    Column("exclusion_family", Text, nullable=True),
    Column("mod_tags", TextArray, nullable=False, default=list),
    Column("stat_summary", Text, nullable=True),
)

mod_tier = Table(
    "mod_tier",
    metadata,
    Column("mod_id", Text, primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("group_id", Text, nullable=False),
    Column("code", Text, nullable=True),
    Column("affix_name", Text, nullable=True),
    Column("tier_num", SmallInteger, nullable=False, default=1),
    Column("tier_rank", SmallInteger, nullable=False, default=1),
    Column("req_ilvl", SmallInteger, nullable=False, default=1),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
)

mod_tier_stat = Table(
    "mod_tier_stat",
    metadata,
    Column("mod_id", Text, primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("ord", SmallInteger, primary_key=True),
    Column("stat_template", Text, nullable=False),
    Column("min_val_1", Numeric(12, 4), nullable=True),
    Column("max_val_1", Numeric(12, 4), nullable=True),
    Column("min_val_2", Numeric(12, 4), nullable=True),
    Column("max_val_2", Numeric(12, 4), nullable=True),
    Column("keyword_slugs", TextArray, nullable=False, default=list),
)

mod_spawn_weight = Table(
    "mod_spawn_weight",
    metadata,
    Column("mod_id", Text, primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("target_tag", Text, primary_key=True),
    Column("weight", Integer, nullable=False),
    CheckConstraint("weight >= 0", name="ck_mod_spawn_weight_nonneg"),
)

currency_revision = Table(
    "currency_revision",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("category", Text, nullable=False),  # orb | essence | omen | rune | soul_core | augment | catalyst | liquid_emotion | splinter
    Column("stack_size", Integer, nullable=True),
    Column("req_level", SmallInteger, nullable=True),
    Column("effect_text", Text, nullable=True),
    Column("usage_text", Text, nullable=True),
    # Crafting constraint columns
    Column("min_mod_ilvl", SmallInteger, nullable=True),
    Column("essence_tier", Text, nullable=True),  # lesser | normal | greater | perfect | corrupted
    Column("forced_mod_tags", TextArray, nullable=False, default=list),
    Column("omen_trigger_currency", Text, nullable=True),
    Column("omen_affix_scope", Text, nullable=True),  # any | prefix | suffix
    Column("omen_roll_rule", Text, nullable=True),  # standard | lowest_ilvl | matching_tags | double_action
    Column("catalyst_tags", TextArray, nullable=False, default=list),
    Column("verification_status", Text, nullable=False, default="pending"),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
    Column("retrieved_at", TzTimestamp, nullable=True),
)

socketable_effect = Table(
    "socketable_effect",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("effect_kind", Text, primary_key=True),  # socketable | bonded | essence_slot
    Column("slot_target", Text, primary_key=True),
    Column("ord", SmallInteger, primary_key=True),
    Column("stat_text", Text, nullable=False),
    Column("min_val", Numeric(12, 4), nullable=True),
    Column("max_val", Numeric(12, 4), nullable=True),
)

crafting_recipe = Table(
    "crafting_recipe",
    metadata,
    Column("recipe_id", Text, primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("bench_type", Text, nullable=False),  # reforging | unique_runeforging | instilling
    Column("output_entity_id", Text, nullable=True),
    Column("output_summary", Text, nullable=False),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
)

crafting_recipe_input = Table(
    "crafting_recipe_input",
    metadata,
    Column("recipe_id", Text, primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("ord", SmallInteger, primary_key=True),
    Column("input_entity_id", Text, nullable=True),
    Column("input_filter_desc", Text, nullable=False),
    Column("quantity", SmallInteger, nullable=False, default=1),
)

# ---------------------------------------------------------------------------
# Module 3 (Phase B): Gems, Skills, Ascendancies & Passive Nodes
# ---------------------------------------------------------------------------

gem_revision = Table(
    "gem_revision",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("gem_kind", Text, nullable=False),  # skill | support | spirit | granted
    Column("is_meta", Boolean, nullable=False, default=False),
    Column("is_lineage", Boolean, nullable=False, default=False),
    Column("color", Text, nullable=True),
    Column("tier", SmallInteger, nullable=True),
    Column("req_level", SmallInteger, nullable=True),
    Column("cast_time_ms", Integer, nullable=True),
    Column("crit_chance_pct", Numeric(6, 2), nullable=True),
    Column("attack_speed_pct", Integer, nullable=True),
    Column("spirit_reservation", Integer, nullable=True),
    Column("mana_cost_text", Text, nullable=True),
    Column("tags", TextArray, nullable=False, default=list),
    Column("description_lines", TextArray, nullable=False, default=list),
    Column("quality_lines", TextArray, nullable=False, default=list),
    Column("verification_status", Text, nullable=False, default="pending"),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
    Column("retrieved_at", TzTimestamp, nullable=True),
)

gem_level = Table(
    "gem_level",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("level", SmallInteger, primary_key=True),
    Column("req_level", SmallInteger, nullable=True),
    Column("req_str", SmallInteger, nullable=True),
    Column("req_dex", SmallInteger, nullable=True),
    Column("req_int", SmallInteger, nullable=True),
    Column("mana_cost", Integer, nullable=True),
    Column("spirit_cost", Integer, nullable=True),
    Column("cooldown_ms", Integer, nullable=True),
    Column("damage_effectiveness_pct", Numeric(8, 2), nullable=True),
    Column("stat_lines", TextArray, nullable=False, default=list),
    Column("stat_numbers", FloatArray, nullable=False, default=list),
)

ascendancy_class = Table(
    "ascendancy_class",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("base_class", Text, nullable=False),
    Column("summary", Text, nullable=True),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
)

passive_node = Table(
    "passive_node",
    metadata,
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), primary_key=True),
    Column("game_version", Text, primary_key=True),
    Column("node_kind", Text, nullable=False),  # keystone | notable | ascendancy_notable | ascendancy_small | timeless_keystone | timeless_notable
    Column("ascendancy_id", Text, nullable=True),
    Column("timeless_faction", Text, nullable=True),
    Column("stat_lines", TextArray, nullable=False, default=list),
    Column("flavour_or_reminder", Text, nullable=True),
    Column("granted_skill_id", Text, nullable=True),
    Column("anoint_emotion_ids", TextArray, nullable=False, default=list),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
)

# ---------------------------------------------------------------------------
# Indexes
# ---------------------------------------------------------------------------

Index("ix_entity_type", entity.c.type)
Index("ix_entity_type_slug", entity.c.type, entity.c.poe2db_slug)
Index("ix_entity_canonical_name", entity.c.canonical_name)
Index("ix_entity_relation_from", entity_relation.c.game_version, entity_relation.c.from_id)
Index("ix_entity_relation_to", entity_relation.c.game_version, entity_relation.c.to_id)
Index("ix_document_chunk_doc", document_chunk.c.document_id, document_chunk.c.game_version)
Index("ix_base_item_class", base_item_revision.c.game_version, base_item_revision.c.item_class)
Index("ix_mod_group_domain_affix", mod_group.c.game_version, mod_group.c.domain, mod_group.c.affix_type)
Index("ix_mod_group_exclusion", mod_group.c.game_version, mod_group.c.exclusion_family)
Index("ix_mod_tier_group", mod_tier.c.game_version, mod_tier.c.group_id)
Index("ix_mod_tier_ilvl", mod_tier.c.game_version, mod_tier.c.req_ilvl)
Index("ix_mod_weight_lookup", mod_spawn_weight.c.game_version, mod_spawn_weight.c.target_tag, mod_spawn_weight.c.mod_id)
Index("ix_currency_category", currency_revision.c.game_version, currency_revision.c.category)
Index("ix_gem_kind", gem_revision.c.game_version, gem_revision.c.gem_kind)
Index("ix_passive_kind", passive_node.c.game_version, passive_node.c.node_kind)

DEFAULT_DATABASE_URL = "postgresql+psycopg://poe2_rw:poe2_rw_dev@127.0.0.1:5432/poe2"


def get_database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


_engine: Engine | None = None


def get_engine(url: str | None = None) -> Engine:
    global _engine
    if url is not None:
        return create_engine(url, future=True)
    if _engine is None:
        _engine = create_engine(get_database_url(), future=True)
    return _engine


def set_engine(engine: Engine | None) -> None:
    """Override the process-wide default engine (useful for tests and CLI)."""
    global _engine
    _engine = engine
