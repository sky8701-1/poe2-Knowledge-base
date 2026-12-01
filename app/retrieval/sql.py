"""Relational SQL retrieval layer: typed entity aggregation, bilingual search, and document search."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import String, case, cast, func, or_, select, text
from sqlalchemy.engine import Connection, Engine

from app.db import (
    ascendancy_class,
    base_item_revision,
    currency_revision,
    document,
    document_chunk,
    entity,
    entity_relation,
    gem_level,
    gem_revision,
    passive_node,
    release,
    release_state,
    socketable_effect,
    source,
    unique_item_mod,
    unique_item_revision,
)

_LEGACY_GEM_TYPES = frozenset({"skill_gem", "support_gem", "spirit_gem"})


def _json_safe(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if isinstance(val, dict):
        return {k: _json_safe(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_json_safe(v) for v in val]
    return val


def current_version(engine: Engine) -> str | None:
    with engine.connect() as conn:
        row = conn.execute(release_state.select().where(release_state.c.id == 1)).first()
        return row.current_game_version if row else None


def list_releases(engine: Engine) -> list[dict[str, Any]]:
    cur = current_version(engine)
    with engine.connect() as conn:
        rows = conn.execute(select(release).order_by(release.c.id)).mappings().all()
    out: list[dict[str, Any]] = []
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


def _normalize_lookup_id(entity_id: str) -> list[str]:
    candidates = [entity_id]
    if ":" in entity_id:
        etype, slug = entity_id.split(":", 1)
        if etype in _LEGACY_GEM_TYPES:
            candidates.insert(0, f"gem:{slug.replace('-', '_')}")
            candidates.append(f"gem:{slug}")
        elif "-" in slug:
            candidates.append(f"{etype}:{slug.replace('-', '_')}")
    return list(dict.fromkeys(candidates))


def _load_domain_detail(
    conn: Connection,
    etype: str,
    eid: str,
    version: str,
) -> tuple[dict[str, Any] | None, str | None, str]:
    """Return ``(typed_data, source_id, verification_status)`` from the domain table."""
    if etype == "base_item":
        r = (
            conn.execute(
                select(base_item_revision).where(
                    base_item_revision.c.entity_id == eid,
                    base_item_revision.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if r is None:
            return None, None, "pending"
        d = {k: _json_safe(v) for k, v in dict(r).items() if k not in ("entity_id", "game_version")}
        return d, r["source_id"], r["verification_status"]

    if etype == "unique_item":
        r = (
            conn.execute(
                select(unique_item_revision).where(
                    unique_item_revision.c.entity_id == eid,
                    unique_item_revision.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if r is None:
            return None, None, "pending"
        mods = (
            conn.execute(
                select(unique_item_mod)
                .where(
                    unique_item_mod.c.entity_id == eid,
                    unique_item_mod.c.game_version == version,
                )
                .order_by(unique_item_mod.c.mod_kind, unique_item_mod.c.ord)
            )
            .mappings()
            .all()
        )
        d = {k: _json_safe(v) for k, v in dict(r).items() if k not in ("entity_id", "game_version")}
        d["mods"] = [
            {k: _json_safe(v) for k, v in dict(m).items() if k not in ("entity_id", "game_version")}
            for m in mods
        ]
        return d, r["source_id"], r["verification_status"]

    if etype == "currency":
        r = (
            conn.execute(
                select(currency_revision).where(
                    currency_revision.c.entity_id == eid,
                    currency_revision.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if r is None:
            return None, None, "pending"
        socks = (
            conn.execute(
                select(socketable_effect)
                .where(
                    socketable_effect.c.entity_id == eid,
                    socketable_effect.c.game_version == version,
                )
                .order_by(
                    socketable_effect.c.effect_kind,
                    socketable_effect.c.slot_target,
                    socketable_effect.c.ord,
                )
            )
            .mappings()
            .all()
        )
        d = {k: _json_safe(v) for k, v in dict(r).items() if k not in ("entity_id", "game_version")}
        d["slot_effects"] = [
            {k: _json_safe(v) for k, v in dict(s).items() if k not in ("entity_id", "game_version")}
            for s in socks
        ]
        return d, r["source_id"], r["verification_status"]

    if etype == "gem":
        r = (
            conn.execute(
                select(gem_revision).where(
                    gem_revision.c.entity_id == eid,
                    gem_revision.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if r is None:
            return None, None, "pending"
        lvls = (
            conn.execute(
                select(gem_level)
                .where(
                    gem_level.c.entity_id == eid,
                    gem_level.c.game_version == version,
                )
                .order_by(gem_level.c.level)
            )
            .mappings()
            .all()
        )
        d = {k: _json_safe(v) for k, v in dict(r).items() if k not in ("entity_id", "game_version")}
        d["levels"] = [
            {k: _json_safe(v) for k, v in dict(lv).items() if k not in ("entity_id", "game_version")}
            for lv in lvls
        ]
        return d, r["source_id"], r["verification_status"]

    if etype == "ascendancy":
        r = (
            conn.execute(
                select(ascendancy_class).where(
                    ascendancy_class.c.entity_id == eid,
                    ascendancy_class.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if r is None:
            return None, None, "pending"
        d = {k: _json_safe(v) for k, v in dict(r).items() if k not in ("entity_id", "game_version")}
        return d, r["source_id"], "pending"

    if etype == "passive":
        r = (
            conn.execute(
                select(passive_node).where(
                    passive_node.c.entity_id == eid,
                    passive_node.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if r is None:
            return None, None, "pending"
        d = {k: _json_safe(v) for k, v in dict(r).items() if k not in ("entity_id", "game_version")}
        return d, r["source_id"], "pending"

    return {}, None, "pending"


def get_entity(
    engine: Engine,
    entity_id: str,
    game_version: str | None = None,
) -> dict[str, Any] | None:
    version = game_version or current_version(engine)
    if version is None:
        return None
    candidates = _normalize_lookup_id(entity_id)

    with engine.connect() as conn:
        ent_row = None
        for cid in candidates:
            ent_row = conn.execute(select(entity).where(entity.c.id == cid)).mappings().first()
            if ent_row is not None:
                break
        if ent_row is None:
            return None

        eid = ent_row["id"]
        detail, src_id, v_status = _load_domain_detail(conn, ent_row["type"], eid, version)
        if detail is None:
            return None

        rels = (
            conn.execute(
                select(entity_relation)
                .where(
                    entity_relation.c.game_version == version,
                    entity_relation.c.from_id == eid,
                )
                .order_by(entity_relation.c.rel_type, entity_relation.c.ord)
            )
            .mappings()
            .all()
        )

        src_ids = {src_id} if src_id else set()
        for rel in rels:
            if rel["source_id"]:
                src_ids.add(rel["source_id"])
        src_rows = (
            conn.execute(select(source).where(source.c.id.in_(sorted(src_ids)))).mappings().all()
            if src_ids
            else []
        )

    return {
        "entity_id": eid,
        "type": ent_row["type"],
        "poe2db_slug": ent_row["poe2db_slug"],
        "name": ent_row["canonical_name"],
        "name_zh": ent_row["name_zh"],
        "aliases": list(ent_row["aliases"] or []),
        "icon_url": ent_row["icon_url"],
        "game_version": version,
        "verification_status": v_status,
        "data": detail,
        "relations": [
            {"rel_type": r["rel_type"], "to_id": r["to_id"], "note": r["note"]}
            for r in rels
        ],
        "sources": [
            {
                "id": s["id"],
                "url": s["url"],
                "kind": s["kind"],
                "retrieved_at": s["retrieved_at"].isoformat() if s["retrieved_at"] else None,
            }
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
    q_clean = query.strip()
    if not q_clean:
        return []
    pattern = f"%{q_clean}%"
    exact_low = q_clean.lower()

    if entity_type in _LEGACY_GEM_TYPES:
        entity_type = "gem"

    with engine.connect() as conn:
        if conn.dialect.name == "postgresql":
            alias_expr = func.array_to_string(entity.c.aliases, ",")
        else:
            alias_expr = cast(entity.c.aliases, String)

        rank_expr = case(
            (func.lower(entity.c.canonical_name) == exact_low, 0),
            (func.lower(func.coalesce(entity.c.name_zh, "")) == exact_low, 1),
            else_=2,
        )
        stmt = select(entity).where(
            or_(
                entity.c.canonical_name.ilike(pattern),
                entity.c.name_zh.ilike(pattern),
                alias_expr.ilike(pattern),
            )
        )
        if entity_type:
            stmt = stmt.where(entity.c.type == entity_type)
        stmt = stmt.order_by(rank_expr, entity.c.canonical_name).limit(limit)
        rows = conn.execute(stmt).mappings().all()

    return [
        {
            "entity_id": r["id"],
            "type": r["type"],
            "name": r["canonical_name"],
            "name_zh": r["name_zh"],
            "poe2db_slug": r["poe2db_slug"],
        }
        for r in rows
    ]


def search_documents(
    engine: Engine,
    query: str,
    game_version: str | None = None,
    kind: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search mechanics and patch-note chunks via PostgreSQL FTS (or portable fallback)."""
    version = game_version or current_version(engine)
    q_clean = query.strip()
    if not q_clean:
        return []

    with engine.connect() as conn:
        if conn.dialect.name == "postgresql":
            ts_doc = func.to_tsvector(
                text("'english'"),
                func.coalesce(document_chunk.c.heading, "") + " " + document_chunk.c.text,
            )
            ts_q = func.plainto_tsquery(text("'english'"), q_clean)
            stmt = (
                select(
                    document_chunk,
                    document.c.slug,
                    document.c.kind,
                    document.c.title,
                    source.c.url.label("source_url"),
                    func.ts_rank(ts_doc, ts_q).label("score"),
                )
                .join(document, document.c.id == document_chunk.c.document_id)
                .outerjoin(source, source.c.id == document_chunk.c.source_id)
                .where(ts_doc.op("@@")(ts_q))
            )
            if version:
                stmt = stmt.where(document_chunk.c.game_version == version)
            if kind:
                stmt = stmt.where(document.c.kind == kind)
            stmt = stmt.order_by(text("score DESC")).limit(limit)
            rows = conn.execute(stmt).mappings().all()
        else:
            tokens = [t for t in q_clean.lower().split() if len(t) >= 2] or [q_clean.lower()]
            conds = [
                or_(
                    document_chunk.c.heading.ilike(f"%{tok}%"),
                    document_chunk.c.text.ilike(f"%{tok}%"),
                )
                for tok in tokens
            ]
            stmt = (
                select(
                    document_chunk,
                    document.c.slug,
                    document.c.kind,
                    document.c.title,
                    source.c.url.label("source_url"),
                )
                .join(document, document.c.id == document_chunk.c.document_id)
                .outerjoin(source, source.c.id == document_chunk.c.source_id)
                .where(or_(*conds))
            )
            if version:
                stmt = stmt.where(document_chunk.c.game_version == version)
            if kind:
                stmt = stmt.where(document.c.kind == kind)
            stmt = stmt.limit(limit * 3)
            raw = conn.execute(stmt).mappings().all()
            # Score by number of matched query tokens (heading matches weighted 2x)
            scored: list[tuple[int, Any]] = []
            for r in raw:
                h_low = (r["heading"] or "").lower()
                t_low = (r["text"] or "").lower()
                sc = sum((2 if tok in h_low else 0) + (1 if tok in t_low else 0) for tok in tokens)
                scored.append((sc, r))
            scored.sort(key=lambda x: (-x[0], x[1]["id"]))
            rows = [dict(r, score=float(sc)) for sc, r in scored[:limit]]

    return [
        {
            "document_id": r["document_id"],
            "slug": r["slug"],
            "kind": r["kind"],
            "title": r["title"],
            "heading": r["heading"],
            "text": r["text"],
            "game_version": r["game_version"],
            "source_url": r["source_url"],
            "score": round(float(r.get("score", 1.0)), 4),
        }
        for r in rows
    ]
