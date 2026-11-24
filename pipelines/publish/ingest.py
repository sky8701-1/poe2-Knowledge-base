"""Idempotent import into PostgreSQL and release-pointer switching."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from app.db import entity, entity_revision, release, release_state, source


def _to_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def import_records(
    engine: Engine,
    records: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    game_version: str,
    league: str | None = None,
    index_batch: str | None = None,
) -> dict[str, int]:
    """Import sources, entities and revisions idempotently.

    Re-running with identical input produces no new rows (upsert semantics).
    """
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        for s in sources:
            conn.execute(
                pg_insert(source)
                .values(
                    id=s["id"],
                    url=s["url"],
                    kind=s["kind"],
                    license=s.get("license"),
                    retrieved_at=_to_dt(s["retrieved_at"]),
                    content_hash=s["content_hash"],
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )

        conn.execute(
            pg_insert(release)
            .values(
                game_version=game_version,
                league=league,
                status="candidate",
                index_batch=index_batch,
                published_at=None,
            )
            .on_conflict_do_update(
                index_elements=["game_version"],
                set_={"league": league, "index_batch": index_batch},
            )
        )

        for rec in records:
            conn.execute(
                pg_insert(entity)
                .values(
                    id=rec["entity_id"],
                    type=rec["entity_type"],
                    canonical_name=rec["name"],
                    aliases=rec.get("aliases", []),
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )

            stmt = pg_insert(entity_revision).values(
                entity_id=rec["entity_id"],
                game_version=rec["game_version"],
                schema_version=rec["schema_version"],
                content=rec["content"],
                verification_status=rec.get("verification_status", "pending"),
                source_ids=rec["source_ids"],
                retrieved_at=_to_dt(rec["retrieved_at"]) if rec.get("retrieved_at") else now,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["entity_id", "game_version"],
                set_={
                    "schema_version": stmt.excluded.schema_version,
                    "content": stmt.excluded.content,
                    "verification_status": stmt.excluded.verification_status,
                    "source_ids": stmt.excluded.source_ids,
                    "retrieved_at": stmt.excluded.retrieved_at,
                },
            )
            conn.execute(stmt)

    return {
        "sources": len(sources),
        "entities": len(records),
        "revisions": len(records),
    }


def activate_release(engine: Engine, game_version: str) -> None:
    """Atomically switch the current release pointer to ``game_version``."""
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        conn.execute(
            release.update()
            .where(release.c.status == "published")
            .values(status="superseded")
        )
        conn.execute(
            release.update()
            .where(release.c.game_version == game_version)
            .values(status="published", published_at=now)
        )
        conn.execute(
            pg_insert(release_state)
            .values(id=1, current_game_version=game_version)
            .on_conflict_do_update(
                index_elements=["id"],
                set_={"current_game_version": game_version},
            )
        )


def current_version(engine: Engine) -> str | None:
    with engine.connect() as conn:
        row = conn.execute(
            release_state.select().where(release_state.c.id == 1)
        ).first()
        return row.current_game_version if row else None
