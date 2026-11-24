"""Database schema (SQLAlchemy Core) and connection helpers."""

from __future__ import annotations

import os

from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP
from sqlalchemy.engine import Engine

metadata = MetaData()

release = Table(
    "release",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("game_version", Text, nullable=False, unique=True),
    Column("league", Text, nullable=True),
    Column("status", Text, nullable=False, server_default="draft"),
    Column("index_batch", Text, nullable=True),
    Column("published_at", TIMESTAMP(timezone=True), nullable=True),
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
    Column("retrieved_at", TIMESTAMP(timezone=True), nullable=False),
    Column("content_hash", Text, nullable=False),
)

entity = Table(
    "entity",
    metadata,
    Column("id", Text, primary_key=True),
    Column("type", Text, nullable=False),
    Column("canonical_name", Text, nullable=False),
    Column("aliases", ARRAY(Text), nullable=False, server_default="{}"),
)

entity_revision = Table(
    "entity_revision",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("entity_id", Text, ForeignKey("entity.id", ondelete="CASCADE"), nullable=False),
    Column("game_version", Text, nullable=False),
    Column("schema_version", Integer, nullable=False),
    Column("content", JSONB, nullable=False),
    Column("verification_status", Text, nullable=False, server_default="pending"),
    Column("source_ids", ARRAY(Text), nullable=False),
    Column("retrieved_at", TIMESTAMP(timezone=True), nullable=True),
    UniqueConstraint("entity_id", "game_version", name="uq_entity_revision_entity_version"),
)

evidence = Table(
    "evidence",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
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
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("document_id", Text, ForeignKey("document.id", ondelete="CASCADE"), nullable=False),
    Column("ord", Integer, nullable=False),
    Column("heading", Text, nullable=True),
    Column("text", Text, nullable=False),
    Column("game_version", Text, nullable=False),
    Column("source_id", Text, ForeignKey("source.id", ondelete="SET NULL"), nullable=True),
)

Index("ix_entity_revision_entity_version", entity_revision.c.entity_id, entity_revision.c.game_version)
Index("ix_entity_revision_version", entity_revision.c.game_version)
Index("ix_entity_type", entity.c.type)
Index("ix_document_chunk_doc", document_chunk.c.document_id, document_chunk.c.game_version)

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
