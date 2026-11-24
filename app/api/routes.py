"""Versioned query API (phase 2): releases, exact entity lookup, name search."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.db import get_engine
from app.retrieval import sql

router = APIRouter(prefix="/v1", tags=["query"])


@router.get("/releases")
def releases() -> dict:
    engine = get_engine()
    return {"current": sql.current_version(engine), "releases": sql.list_releases(engine)}


@router.get("/entities/{entity_type}/{entity_slug}")
def get_entity(
    entity_type: str,
    entity_slug: str,
    version: str | None = Query(None, description="game version; defaults to current"),
) -> dict:
    entity_id = f"{entity_type}:{entity_slug}"
    result = sql.get_entity(get_engine(), entity_id, version)
    if result is None:
        raise HTTPException(status_code=404, detail=f"entity {entity_id!r} not found")
    return result


@router.get("/search")
def search(
    q: str = Query(..., min_length=1),
    version: str | None = Query(None),
    entity_type: str | None = Query(None, alias="type"),
    limit: int = Query(20, ge=1, le=100),
) -> dict:
    engine = get_engine()
    results = sql.search_entities(engine, q, version, entity_type, limit)
    return {
        "query": q,
        "game_version": version or sql.current_version(engine),
        "results": results,
    }
