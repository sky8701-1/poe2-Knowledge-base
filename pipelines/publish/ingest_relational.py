"""Batched, idempotent relational ingestion for PostgreSQL and SQLite."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Table, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.db import (
    ascendancy_class,
    base_item_revision,
    crafting_recipe,
    crafting_recipe_input,
    currency_revision,
    entity,
    entity_relation,
    gem_level,
    gem_revision,
    mod_group,
    mod_spawn_weight,
    mod_tier,
    mod_tier_stat,
    passive_node,
    release,
    release_state,
    socketable_effect,
    source,
    unique_item_mod,
    unique_item_revision,
)
from pipelines.models import AliasRecord, EntityRow, RelationalBundle

BATCH_SIZE = 500


def _to_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _chunked(items: list[dict[str, Any]], size: int = BATCH_SIZE) -> Iterable[list[dict[str, Any]]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _dialect_insert(conn: Connection, table: Table):
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    return pg_insert(table)


def _batch_upsert(
    conn: Connection,
    table: Table,
    rows: list[dict[str, Any]],
    conflict_cols: list[str],
    update_cols: list[str] | None = None,
) -> int:
    if not rows:
        return 0
    deduped_map: dict[tuple[Any, ...], dict[str, Any]] = {}
    for r in rows:
        key = tuple(r[c] for c in conflict_cols)
        deduped_map[key] = r
    deduped = list(deduped_map.values())

    for batch in _chunked(deduped):
        ins = _dialect_insert(conn, table).values(batch)
        if update_cols:
            stmt = ins.on_conflict_do_update(
                index_elements=conflict_cols,
                set_={col: getattr(ins.excluded, col) for col in update_cols},
            )
        else:
            stmt = ins.on_conflict_do_nothing(index_elements=conflict_cols)
        conn.execute(stmt)
    return len(deduped)


def _merge_entities_and_aliases(
    conn: Connection,
    entities: list[EntityRow],
    aliases: list[AliasRecord],
) -> tuple[int, int]:
    """Idempotently upsert ``entity`` rows and merge deduplicated ``name_zh`` / ``aliases``."""
    merged_entities: dict[str, dict[str, Any]] = {}
    for e in entities:
        prev = merged_entities.get(e.id)
        if prev is None:
            merged_entities[e.id] = {
                "id": e.id,
                "type": e.type,
                "poe2db_slug": e.poe2db_slug,
                "canonical_name": e.canonical_name,
                "name_zh": e.name_zh,
                "aliases": sorted(set(e.aliases)),
                "icon_url": e.icon_url,
            }
        else:
            prev["poe2db_slug"] = prev["poe2db_slug"] or e.poe2db_slug
            prev["name_zh"] = prev["name_zh"] or e.name_zh
            prev["icon_url"] = prev["icon_url"] or e.icon_url
            prev["aliases"] = sorted(set(prev["aliases"]) | set(e.aliases))

    alias_by_id: dict[str, AliasRecord] = {}
    for a in aliases:
        if a.entity_id not in alias_by_id:
            alias_by_id[a.entity_id] = AliasRecord(
                entity_id=a.entity_id,
                name_zh=a.name_zh,
                aliases=sorted(set(a.aliases)),
            )
        else:
            prev_a = alias_by_id[a.entity_id]
            alias_by_id[a.entity_id] = AliasRecord(
                entity_id=a.entity_id,
                name_zh=prev_a.name_zh or a.name_zh,
                aliases=sorted(set(prev_a.aliases) | set(a.aliases)),
            )

    orphan_aliases: list[AliasRecord] = []
    for eid, a in alias_by_id.items():
        if eid in merged_entities:
            target = merged_entities[eid]
            target["name_zh"] = a.name_zh or target["name_zh"]
            extra = set(a.aliases)
            if a.name_zh:
                extra.add(a.name_zh)
            target["aliases"] = sorted(set(target["aliases"]) | extra)
        else:
            orphan_aliases.append(a)

    target_ids = list(set(merged_entities.keys()) | {a.entity_id for a in orphan_aliases})
    existing_map: dict[str, tuple[str | None, list[str], str | None]] = {}
    for batch_ids in _chunked([{"id": tid} for tid in target_ids]):
        id_list = [x["id"] for x in batch_ids]
        rows = conn.execute(
            select(entity.c.id, entity.c.name_zh, entity.c.aliases, entity.c.icon_url).where(
                entity.c.id.in_(id_list)
            )
        ).all()
        for r in rows:
            existing_map[r.id] = (r.name_zh, list(r.aliases or []), r.icon_url)

    for eid, row in merged_entities.items():
        if eid in existing_map:
            ex_zh, ex_aliases, ex_icon = existing_map[eid]
            row["name_zh"] = row["name_zh"] or ex_zh
            row["icon_url"] = row["icon_url"] or ex_icon
            row["aliases"] = sorted(set(ex_aliases) | set(row["aliases"]))

    ent_count = _batch_upsert(
        conn,
        entity,
        list(merged_entities.values()),
        conflict_cols=["id"],
        update_cols=["poe2db_slug", "canonical_name", "name_zh", "aliases", "icon_url"],
    )

    for a in orphan_aliases:
        if a.entity_id not in existing_map:
            continue
        ex_zh, ex_aliases, _ = existing_map[a.entity_id]
        extra = set(a.aliases)
        if a.name_zh:
            extra.add(a.name_zh)
        new_aliases = sorted(set(ex_aliases) | extra)
        conn.execute(
            entity.update()
            .where(entity.c.id == a.entity_id)
            .values(name_zh=a.name_zh or ex_zh, aliases=new_aliases)
        )

    return ent_count, len(alias_by_id)


def import_bundle(
    engine: Engine,
    bundle: RelationalBundle,
    game_version: str,
    league: str | None = None,
    index_batch: str | None = None,
) -> dict[str, int]:
    """Import a typed ``RelationalBundle`` idempotently into all v2 tables."""
    now = datetime.now(UTC)

    with engine.begin() as conn:
        ins_rel = _dialect_insert(conn, release).values(
            game_version=game_version,
            league=league,
            status="candidate",
            index_batch=index_batch,
            published_at=None,
        )
        conn.execute(
            ins_rel.on_conflict_do_update(
                index_elements=["game_version"],
                set_={"league": league, "index_batch": index_batch},
            )
        )

        src_rows = [
            {
                "id": s.id,
                "url": s.url,
                "kind": s.kind,
                "license": s.license,
                "retrieved_at": _to_dt(s.retrieved_at) or now,
                "content_hash": s.content_hash,
            }
            for s in bundle.sources
        ]
        n_sources = _batch_upsert(conn, source, src_rows, conflict_cols=["id"])

        n_entities, n_aliases = _merge_entities_and_aliases(conn, bundle.entities, bundle.aliases)

        known_eids = {r[0] for r in conn.execute(select(entity.c.id)).all()}
        stub_entities: list[dict[str, Any]] = []
        for se in bundle.socketable_effects:
            if se.entity_id not in known_eids:
                known_eids.add(se.entity_id)
                slug = se.entity_id.split(":", 1)[-1]
                stub_entities.append(
                    {
                        "id": se.entity_id,
                        "type": "currency",
                        "poe2db_slug": slug,
                        "canonical_name": slug.replace("_", " ").title(),
                        "name_zh": None,
                        "aliases": [],
                        "icon_url": None,
                    }
                )
        if stub_entities:
            _batch_upsert(conn, entity, stub_entities, conflict_cols=["id"])

        rel_rows = [r.model_dump() for r in bundle.relations if r.from_id in known_eids]
        n_relations = _batch_upsert(
            conn,
            entity_relation,
            rel_rows,
            conflict_cols=["game_version", "from_id", "rel_type", "to_id"],
            update_cols=["ord", "note", "source_id"],
        )

        bi_rows = []
        for b in bundle.base_items:
            d = b.model_dump()
            d["retrieved_at"] = _to_dt(d["retrieved_at"]) or now
            bi_rows.append(d)
        n_base_items = _batch_upsert(
            conn,
            base_item_revision,
            bi_rows,
            conflict_cols=["entity_id", "game_version"],
            update_cols=[
                c.name for c in base_item_revision.columns if c.name not in ("entity_id", "game_version")
            ],
        )

        ui_rows = []
        for u in bundle.unique_items:
            d = u.model_dump()
            d["retrieved_at"] = _to_dt(d["retrieved_at"]) or now
            ui_rows.append(d)
        n_uniques = _batch_upsert(
            conn,
            unique_item_revision,
            ui_rows,
            conflict_cols=["entity_id", "game_version"],
            update_cols=[
                c.name for c in unique_item_revision.columns if c.name not in ("entity_id", "game_version")
            ],
        )

        n_unique_mods = _batch_upsert(
            conn,
            unique_item_mod,
            [m.model_dump() for m in bundle.unique_item_mods],
            conflict_cols=["entity_id", "game_version", "mod_kind", "ord"],
            update_cols=[
                "template_text",
                "min_val_1",
                "max_val_1",
                "min_val_2",
                "max_val_2",
                "keyword_slugs",
            ],
        )

        n_mod_groups = _batch_upsert(
            conn,
            mod_group,
            [g.model_dump() for g in bundle.mod_groups],
            conflict_cols=["group_id", "game_version"],
            update_cols=["domain", "affix_type", "exclusion_family", "mod_tags", "stat_summary"],
        )

        n_mod_tiers = _batch_upsert(
            conn,
            mod_tier,
            [t.model_dump() for t in bundle.mod_tiers],
            conflict_cols=["mod_id", "game_version"],
            update_cols=[
                "group_id",
                "code",
                "affix_name",
                "tier_num",
                "tier_rank",
                "req_ilvl",
                "source_id",
            ],
        )

        n_mod_stats = _batch_upsert(
            conn,
            mod_tier_stat,
            [s.model_dump() for s in bundle.mod_tier_stats],
            conflict_cols=["mod_id", "game_version", "ord"],
            update_cols=["stat_template", "min_val_1", "max_val_1", "min_val_2", "max_val_2", "keyword_slugs"],
        )

        n_mod_weights = _batch_upsert(
            conn,
            mod_spawn_weight,
            [w.model_dump() for w in bundle.mod_spawn_weights],
            conflict_cols=["mod_id", "game_version", "target_tag"],
            update_cols=["weight"],
        )

        cur_rows = []
        for c in bundle.currencies:
            d = c.model_dump()
            d["retrieved_at"] = _to_dt(d["retrieved_at"]) or now
            cur_rows.append(d)
        n_currencies = _batch_upsert(
            conn,
            currency_revision,
            cur_rows,
            conflict_cols=["entity_id", "game_version"],
            update_cols=[
                c.name for c in currency_revision.columns if c.name not in ("entity_id", "game_version")
            ],
        )

        n_sock = _batch_upsert(
            conn,
            socketable_effect,
            [s.model_dump() for s in bundle.socketable_effects if s.entity_id in known_eids],
            conflict_cols=["entity_id", "game_version", "effect_kind", "slot_target", "ord"],
            update_cols=["stat_text", "min_val", "max_val"],
        )

        n_recipes = _batch_upsert(
            conn,
            crafting_recipe,
            [r.model_dump() for r in bundle.crafting_recipes],
            conflict_cols=["recipe_id", "game_version"],
            update_cols=["bench_type", "output_entity_id", "output_summary", "source_id"],
        )

        n_recipe_inputs = _batch_upsert(
            conn,
            crafting_recipe_input,
            [ri.model_dump() for ri in bundle.crafting_recipe_inputs],
            conflict_cols=["recipe_id", "game_version", "ord"],
            update_cols=["input_entity_id", "input_filter_desc", "quantity"],
        )

        gem_rows = []
        for g in bundle.gems:
            d = g.model_dump()
            d["retrieved_at"] = _to_dt(d["retrieved_at"]) or now
            gem_rows.append(d)
        n_gems = _batch_upsert(
            conn,
            gem_revision,
            gem_rows,
            conflict_cols=["entity_id", "game_version"],
            update_cols=[
                c.name for c in gem_revision.columns if c.name not in ("entity_id", "game_version")
            ],
        )

        n_gem_levels = _batch_upsert(
            conn,
            gem_level,
            [gl.model_dump() for gl in bundle.gem_levels],
            conflict_cols=["entity_id", "game_version", "level"],
            update_cols=[
                c.name for c in gem_level.columns if c.name not in ("entity_id", "game_version", "level")
            ],
        )

        n_asc = _batch_upsert(
            conn,
            ascendancy_class,
            [a.model_dump() for a in bundle.ascendancies],
            conflict_cols=["entity_id", "game_version"],
            update_cols=["base_class", "summary", "source_id"],
        )

        n_passives = _batch_upsert(
            conn,
            passive_node,
            [p.model_dump() for p in bundle.passives],
            conflict_cols=["entity_id", "game_version"],
            update_cols=[
                c.name for c in passive_node.columns if c.name not in ("entity_id", "game_version")
            ],
        )

    return {
        "sources": n_sources,
        "entities": n_entities,
        "aliases": n_aliases,
        "relations": n_relations,
        "base_items": n_base_items,
        "unique_items": n_uniques,
        "unique_item_mods": n_unique_mods,
        "mod_groups": n_mod_groups,
        "mod_tiers": n_mod_tiers,
        "mod_tier_stats": n_mod_stats,
        "mod_spawn_weights": n_mod_weights,
        "currencies": n_currencies,
        "socketable_effects": n_sock,
        "crafting_recipes": n_recipes,
        "crafting_recipe_inputs": n_recipe_inputs,
        "gems": n_gems,
        "gem_levels": n_gem_levels,
        "ascendancies": n_asc,
        "passives": n_passives,
    }


def activate_release(engine: Engine, game_version: str) -> None:
    """Atomically switch ``release_state`` pointer to ``game_version``."""
    now = datetime.now(UTC)
    with engine.begin() as conn:
        conn.execute(
            release.update().where(release.c.status == "published").values(status="superseded")
        )
        conn.execute(
            release.update()
            .where(release.c.game_version == game_version)
            .values(status="published", published_at=now)
        )
        ins = _dialect_insert(conn, release_state).values(id=1, current_game_version=game_version)
        conn.execute(
            ins.on_conflict_do_update(
                index_elements=["id"],
                set_={"current_game_version": game_version},
            )
        )
