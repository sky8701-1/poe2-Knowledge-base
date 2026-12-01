"""Versioned relational query & crafting calculation API (v2)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.crafting.engine import CraftSimulateRequest, query_mod_pool, simulate_crafting_step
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


@router.get("/docs/search")
def search_docs(
    q: str = Query(..., min_length=1),
    version: str | None = Query(None),
    kind: str | None = Query(None, description="mechanic | patch_note"),
    limit: int = Query(10, ge=1, le=50),
) -> dict:
    engine = get_engine()
    results = sql.search_documents(engine, q, version, kind, limit)
    return {
        "query": q,
        "game_version": version or sql.current_version(engine),
        "results": results,
    }


@router.get("/crafting/mod-pool")
def crafting_mod_pool(
    base_item: str | None = Query(
        None, description="Base item entity_id or slug, e.g. 'withered_wand'"
    ),
    item_class: str | None = Query(
        None, description="Fallback item class if base_item omitted, e.g. 'wand'"
    ),
    attr_archetype: str = Query("none", description="none | str | dex | int | str_int | ..."),
    ilvl: int = Query(82, ge=1, le=100),
    min_mod_ilvl: int = Query(1, ge=1, le=100),
    domain: str = Query("item"),
    affix_type: str | None = Query(
        None,
        description="prefix | suffix | corrupted_implicit | desecrated_prefix | desecrated_suffix",
    ),
    tags: str | None = Query(
        None, description="Comma-separated mod tags filter, e.g. 'caster,lightning'"
    ),
    exclude_groups: str | None = Query(
        None, description="Comma-separated already-present mod_group IDs"
    ),
    version: str | None = Query(None),
) -> dict:
    req_tags = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    excl = [g.strip() for g in exclude_groups.split(",") if g.strip()] if exclude_groups else None
    try:
        return query_mod_pool(
            get_engine(),
            base_item_id=base_item,
            item_class=item_class,
            attr_archetype=attr_archetype,
            ilvl=ilvl,
            min_mod_ilvl=min_mod_ilvl,
            domain=domain,
            affix_type=affix_type,
            required_any_tags=req_tags,
            excluded_groups=excl,
            game_version=version,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/crafting/simulate-step")
def crafting_simulate_step(req: CraftSimulateRequest) -> dict:
    try:
        return simulate_crafting_step(get_engine(), req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
