"""Relational domain schema v2 (replaces entity_revision JSONB blob).

Revision ID: 0002_relational_domain_schema
Revises: 0001_initial
Create Date: 2026-11-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from app.db import metadata

revision = "0002_relational_domain_schema"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Drop legacy wide JSONB table if migrating from v1
    if "entity_revision" in existing_tables:
        op.drop_table("entity_revision")

    # Add v2 directory columns to existing entity table if upgrading in-place
    if "entity" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("entity")}
        if "poe2db_slug" not in existing_cols:
            op.add_column("entity", sa.Column("poe2db_slug", sa.Text(), nullable=True))
        if "name_zh" not in existing_cols:
            op.add_column("entity", sa.Column("name_zh", sa.Text(), nullable=True))
        if "icon_url" not in existing_cols:
            op.add_column("entity", sa.Column("icon_url", sa.Text(), nullable=True))

    # Create all newly introduced v2 relational domain tables & standard indexes
    metadata.create_all(bind=bind)

    # PostgreSQL-specific GIN & FTS indexes
    if bind.dialect.name == "postgresql":
        op.execute("CREATE INDEX IF NOT EXISTS ix_entity_aliases_gin ON entity USING gin (aliases)")
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_base_item_mod_pool_tags_gin "
            "ON base_item_revision USING gin (mod_pool_tags)"
        )
        op.execute("CREATE INDEX IF NOT EXISTS ix_mod_group_tags_gin ON mod_group USING gin (mod_tags)")
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_doc_chunk_fts_gin ON document_chunk "
            "USING gin (to_tsvector('english', coalesce(heading, '') || ' ' || text))"
        )


def downgrade() -> None:
    bind = op.get_bind()
    for tbl_name in [
        "passive_node",
        "ascendancy_class",
        "gem_level",
        "gem_revision",
        "crafting_recipe_input",
        "crafting_recipe",
        "socketable_effect",
        "currency_revision",
        "mod_spawn_weight",
        "mod_tier_stat",
        "mod_tier",
        "mod_group",
        "unique_item_mod",
        "unique_item_revision",
        "base_item_revision",
        "entity_relation",
    ]:
        if tbl_name in metadata.tables:
            metadata.tables[tbl_name].drop(bind=bind, checkfirst=True)
