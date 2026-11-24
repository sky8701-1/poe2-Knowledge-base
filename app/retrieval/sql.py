"""SQL retrieval layer: exact entity lookups and release queries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.engine import Engine

from app.db import entity, entity_revision, release, release_state, source


def current_version(engine: Engine) -> str | None:
    with engine.connect() as conn:
        row = conn.execute(release_state.select().where(release_state.c.id == 1)).first()
        return row.current_game_version if row else None


def list_releases(engine: Engine) -> list[dict[str, Any]]:
    cur = current_version(engine)
    with engine.connect() as conn:
        rows = conn.execute(select(release).order_by(release.c.id)).mappings().all()
    out = []
    for r in rows:
        out.append(
            {
                "game_version": r["game_version"],
                "league": r["league"],
                "status": r["status"],
                "index_batch": r["index_batch"],
                "published_at": r["published_at"].isoformat() if r["published_at"] else None,
                "is_current": r["game_version"] == cur,
            }
        )
    return out


def get_entity(
    engine: Engine,
    entity_id: str,
    game_version: str | None = None,
) -> dict[str, Any] | None:
    version = game_version or current_version(engine)
    if version is None:
        return None
    with engine.connect() as conn:
        row = (
            conn.execute(
                select(entity, entity_revision)
                .join(entity_revision, entity_revision.c.entity_id == entity.c.id)
                .where(
                    entity.c.id == entity_id,
                    entity_revision.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        src_rows = conn.execute(
            select(source).where(source.c.id.in_(row["source_ids"]))
        ).mappings().all()
    return {
        "entity_id": row["id"],
        "type": row["type"],
        "name": row["canonical_name"],
        "aliases": row["aliases"],
        "game_version": row["game_version"],
        "schema_version": row["schema_version"],
        "verification_status": row["verification_status"],
        "content": row["content"],
        "sources": [
            {"id": s["id"], "url": s["url"], "kind": s["kind"], "retrieved_at": s["retrieved_at"].isoformat()}
            for s in src_rows
        ],
    }


def search_entities(
    engine: Engine,
    query: str,
    game_version: str | None = None,
    entity_type: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    version = game_version or current_version(engine)
    if version is None:
        return []
    pattern = f"%{query}%"
    stmt = (
        select(entity, entity_revision)
        .join(entity_revision, entity_revision.c.entity_id == entity.c.id)
        .where(entity_revision.c.game_version == version)
    )
    if entity_type:
        stmt = stmt.where(entity.c.type == entity_type)
    stmt = (
        stmt.where(
            or_(
                entity.c.canonical_name.ilike(pattern),
                func.array_to_string(entity.c.aliases, ",").ilike(pattern),
            )
        )
        .order_by(entity.c.canonical_name)
        .limit(limit)
    )
    with engine.connect() as conn:
        rows = conn.execute(stmt).mappings().all()
    return [
        {"entity_id": r["id"], "type": r["type"], "name": r["canonical_name"]}
        for r in rows
    ]
