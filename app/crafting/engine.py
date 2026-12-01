"""Relational SQL engine for PoE2 Modifier Pool lookup and Crafting Step simulation."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.db import (
    base_item_revision,
    currency_revision,
    entity,
    mod_group,
    mod_spawn_weight,
    mod_tier,
    mod_tier_stat,
)
from app.domain.identifiers import derive_mod_pool_tags, normalize_item_class
from app.retrieval.sql import current_version


class CraftSimulateRequest(BaseModel):
    base_item_id: str | None = Field(
        default=None, description="e.g. 'base_item:withered_wand' or slug 'withered_wand'"
    )
    item_class: str | None = Field(default=None, description="Fallback class if base_item_id omitted, e.g. 'wand'")
    attr_archetype: str = Field(default="none", description="str | dex | int | str_int | ...")
    ilvl: int = Field(default=80, ge=1, le=100)
    currency_id: str = Field(description="e.g. 'currency:exalted_orb' or 'greater_exalted_orb'")
    omen_ids: list[str] = Field(default_factory=list)
    existing_mod_ids: list[str] = Field(default_factory=list)
    existing_groups: list[str] = Field(default_factory=list)
    existing_tags: list[str] = Field(default_factory=list)
    target_tags: list[str] = Field(
        default_factory=list,
        description="Optional tags to compute cumulative hit chance (e.g. ['caster', 'lightning'])",
    )
    game_version: str | None = None


def _norm_eid(prefix: str, raw: str) -> str:
    return raw if ":" in raw else f"{prefix}:{raw.lower()}"


def _resolve_pool_tags(
    conn: Any,
    version: str,
    base_item_id: str | None,
    item_class: str | None,
    attr_archetype: str,
) -> tuple[dict[str, Any] | None, list[str]]:
    if base_item_id:
        eid = _norm_eid("base_item", base_item_id)
        row = (
            conn.execute(
                select(entity.c.canonical_name, entity.c.name_zh, base_item_revision)
                .join(base_item_revision, base_item_revision.c.entity_id == entity.c.id)
                .where(
                    base_item_revision.c.entity_id == eid,
                    base_item_revision.c.game_version == version,
                )
            )
            .mappings()
            .first()
        )
        if row is not None:
            tags = list(row["mod_pool_tags"] or [])
            if not tags:
                tags = derive_mod_pool_tags(row["item_class"], row["attr_archetype"])
            item_info = {
                "entity_id": row["entity_id"],
                "name": row["canonical_name"],
                "name_zh": row["name_zh"],
                "item_class": row["item_class"],
                "attr_archetype": row["attr_archetype"],
                "mod_pool_tags": tags,
            }
            return item_info, tags

    if item_class:
        cls = normalize_item_class(item_class)
        tags = derive_mod_pool_tags(cls, attr_archetype)
        return {
            "entity_id": None,
            "name": item_class,
            "name_zh": None,
            "item_class": cls,
            "attr_archetype": attr_archetype,
            "mod_pool_tags": tags,
        }, tags

    raise ValueError("either a valid base_item_id or item_class must be provided")


def query_mod_pool(
    engine: Engine,
    *,
    base_item_id: str | None = None,
    item_class: str | None = None,
    attr_archetype: str = "none",
    ilvl: int = 82,
    min_mod_ilvl: int = 1,
    domain: str = "item",
    affix_type: str | None = None,
    required_any_tags: list[str] | None = None,
    excluded_groups: list[str] | None = None,
    excluded_families: list[str] | None = None,
    game_version: str | None = None,
) -> dict[str, Any]:
    """Compute the exact rollable modifier pool, weights, item-local T1 ilvl thresholds, and probabilities."""
    version = game_version or current_version(engine)
    if version is None:
        raise ValueError("no active game_version found")

    excluded_grp = set(excluded_groups or [])
    excluded_fam = set(excluded_families or [])
    req_tags = {t.lower() for t in (required_any_tags or []) if t}

    with engine.connect() as conn:
        item_info, pool_tags = _resolve_pool_tags(
            conn, version, base_item_id, item_class, attr_archetype
        )
        tag_priority = {t: idx for idx, t in enumerate(pool_tags)}

        stmt = (
            select(
                mod_group.c.group_id,
                mod_group.c.domain,
                mod_group.c.affix_type,
                mod_group.c.exclusion_family,
                mod_group.c.mod_tags,
                mod_group.c.stat_summary,
                mod_tier.c.mod_id,
                mod_tier.c.code,
                mod_tier.c.affix_name,
                mod_tier.c.tier_num,
                mod_tier.c.tier_rank,
                mod_tier.c.req_ilvl,
                mod_spawn_weight.c.target_tag,
                mod_spawn_weight.c.weight,
            )
            .join(
                mod_tier,
                (mod_tier.c.mod_id == mod_spawn_weight.c.mod_id)
                & (mod_tier.c.game_version == mod_spawn_weight.c.game_version),
            )
            .join(
                mod_group,
                (mod_group.c.group_id == mod_tier.c.group_id)
                & (mod_group.c.game_version == mod_tier.c.game_version),
            )
            .where(
                mod_spawn_weight.c.game_version == version,
                mod_spawn_weight.c.target_tag.in_(pool_tags),
                mod_spawn_weight.c.weight > 0,
                mod_group.c.domain == domain,
            )
        )
        if affix_type:
            stmt = stmt.where(mod_group.c.affix_type == affix_type)

        raw_rows = conn.execute(stmt).mappings().all()

        # Deduplicate per mod_id choosing the most specific pool_tag on THIS item
        best_row_by_mod: dict[str, dict[str, Any]] = {}
        for r in raw_rows:
            mid = r["mod_id"]
            prio = tag_priority.get(r["target_tag"], 999)
            if mid not in best_row_by_mod or prio < tag_priority.get(
                best_row_by_mod[mid]["target_tag"], 999
            ):
                best_row_by_mod[mid] = dict(r)

        # Compute item-specific tier_rank (1 = highest ilvl spawnable on THIS item) & T1 ilvl threshold
        by_group_all: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in best_row_by_mod.values():
            by_group_all[r["group_id"]].append(r)

        t1_ilvl_by_group: dict[str, int] = {}
        for gid, grp_rows in by_group_all.items():
            grp_rows.sort(key=lambda x: (-x["req_ilvl"], x["mod_id"]))
            t1_ilvl_by_group[gid] = grp_rows[0]["req_ilvl"]
            for idx, r in enumerate(grp_rows, start=1):
                r["item_tier_rank"] = idx

        # Filter to rollable tiers within [min_mod_ilvl, ilvl] and not blocked by mutual exclusion
        eligible_rows: list[dict[str, Any]] = []
        for r in best_row_by_mod.values():
            if r["group_id"] in excluded_grp:
                continue
            if r["exclusion_family"] and r["exclusion_family"] in excluded_fam:
                continue
            if not (min_mod_ilvl <= r["req_ilvl"] <= ilvl):
                continue
            eligible_rows.append(r)

        eligible_ids = [r["mod_id"] for r in eligible_rows]
        stats_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if eligible_ids:
            st_rows = (
                conn.execute(
                    select(mod_tier_stat)
                    .where(
                        mod_tier_stat.c.game_version == version,
                        mod_tier_stat.c.mod_id.in_(eligible_ids),
                    )
                    .order_by(mod_tier_stat.c.mod_id, mod_tier_stat.c.ord)
                )
                .mappings()
                .all()
            )
            for s in st_rows:
                stats_map[s["mod_id"]].append(
                    {
                        "template": s["stat_template"],
                        "min_val_1": float(s["min_val_1"]) if s["min_val_1"] is not None else None,
                        "max_val_1": float(s["max_val_1"]) if s["max_val_1"] is not None else None,
                        "min_val_2": float(s["min_val_2"]) if s["min_val_2"] is not None else None,
                        "max_val_2": float(s["max_val_2"]) if s["max_val_2"] is not None else None,
                    }
                )

    affix_totals: dict[str, int] = defaultdict(int)
    for r in eligible_rows:
        affix_totals[r["affix_type"]] += int(r["weight"])

    filtered_rows = eligible_rows
    if req_tags:
        filtered_rows = [
            r
            for r in eligible_rows
            if req_tags.intersection({t.lower() for t in (r["mod_tags"] or [])})
        ]

    filtered_total_weight = sum(int(r["weight"]) for r in filtered_rows)
    unfiltered_total_weight = sum(int(r["weight"]) for r in eligible_rows)

    filtered_rows.sort(key=lambda x: (x["affix_type"], x["group_id"], x["item_tier_rank"]))
    tiers_out: list[dict[str, Any]] = []
    for r in filtered_rows:
        atype = r["affix_type"]
        denom_affix = affix_totals[atype] or 1
        w = int(r["weight"])
        tiers_out.append(
            {
                "mod_id": r["mod_id"],
                "group_id": r["group_id"],
                "exclusion_family": r["exclusion_family"],
                "affix_type": atype,
                "affix_name": r["affix_name"],
                "tier_rank": r["item_tier_rank"],
                "req_ilvl": r["req_ilvl"],
                "t1_req_ilvl": t1_ilvl_by_group.get(r["group_id"]),
                "mod_tags": list(r["mod_tags"] or []),
                "matched_spawn_tag": r["target_tag"],
                "weight": w,
                "affix_pool_prob_pct": round(w / denom_affix * 100.0, 4),
                "filtered_pool_prob_pct": round(w / filtered_total_weight * 100.0, 4)
                if filtered_total_weight > 0
                else 0.0,
                "stats": stats_map.get(r["mod_id"], []),
            }
        )

    return {
        "game_version": version,
        "item": item_info,
        "ilvl": ilvl,
        "min_mod_ilvl": min_mod_ilvl,
        "affix_pool_weights": dict(affix_totals),
        "unfiltered_total_weight": unfiltered_total_weight,
        "filtered_total_weight": filtered_total_weight,
        "total_tiers": len(tiers_out),
        "tiers": tiers_out,
    }


def _load_currency_meta(conn: Any, version: str, cid: str) -> dict[str, Any]:
    full_id = _norm_eid("currency", cid)
    row = (
        conn.execute(
            select(entity.c.canonical_name, currency_revision)
            .join(currency_revision, currency_revision.c.entity_id == entity.c.id)
            .where(
                currency_revision.c.entity_id == full_id,
                currency_revision.c.game_version == version,
            )
        )
        .mappings()
        .first()
    )
    if row is not None:
        return dict(row)

    slug = full_id.split(":", 1)[-1]
    min_ilvl = (
        35 if "greater_" in slug and "orb" in slug else (50 if "perfect_" in slug and "orb" in slug else None)
    )
    scope = "prefix" if "sinistral" in slug else ("suffix" if "dextral" in slug else "any")
    rule = (
        "lowest_ilvl"
        if "whittling" in slug
        else (
            "matching_tags"
            if "homogenis" in slug or "homogeniz" in slug
            else ("double_action" if "greater_" in slug and "omen" in slug else "standard")
        )
    )
    return {
        "entity_id": full_id,
        "canonical_name": slug.replace("_", " ").title(),
        "category": "omen" if "omen" in slug else ("essence" if "essence" in slug else "orb"),
        "min_mod_ilvl": min_ilvl,
        "forced_mod_tags": [],
        "omen_affix_scope": scope if "omen" in slug else None,
        "omen_roll_rule": rule if "omen" in slug else None,
    }


def simulate_crafting_step(engine: Engine, req: CraftSimulateRequest) -> dict[str, Any]:
    """Simulate a single deterministic/probabilistic PoE2 crafting currency + omen step."""
    version = req.game_version or current_version(engine)
    if version is None:
        raise ValueError("no active game_version found")

    with engine.connect() as conn:
        cur_meta = _load_currency_meta(conn, version, req.currency_id)
        omen_metas = [_load_currency_meta(conn, version, oid) for oid in req.omen_ids]

        existing_groups = set(req.existing_groups)
        existing_families: set[str] = set()
        existing_tags = {t.lower() for t in req.existing_tags if t}
        existing_mods_detail: list[dict[str, Any]] = []

        if req.existing_mod_ids:
            mrows = (
                conn.execute(
                    select(
                        mod_tier.c.mod_id,
                        mod_tier.c.group_id,
                        mod_tier.c.affix_name,
                        mod_tier.c.req_ilvl,
                        mod_group.c.affix_type,
                        mod_group.c.exclusion_family,
                        mod_group.c.mod_tags,
                    )
                    .join(
                        mod_group,
                        (mod_group.c.group_id == mod_tier.c.group_id)
                        & (mod_group.c.game_version == mod_tier.c.game_version),
                    )
                    .where(
                        mod_tier.c.game_version == version,
                        mod_tier.c.mod_id.in_(req.existing_mod_ids),
                    )
                )
                .mappings()
                .all()
            )
            for mr in mrows:
                existing_groups.add(mr["group_id"])
                if mr["exclusion_family"]:
                    existing_families.add(mr["exclusion_family"])
                for t in mr["mod_tags"] or []:
                    existing_tags.add(t.lower())
                existing_mods_detail.append(dict(mr))

    min_mod_ilvl = int(cur_meta.get("min_mod_ilvl") or 1)
    affix_scope: str | None = None
    required_pool_tags: set[str] = {t.lower() for t in (cur_meta.get("forced_mod_tags") or [])}
    roll_count = 1
    whittling_target: dict[str, Any] | None = None

    for om in omen_metas:
        if om.get("omen_affix_scope") in ("prefix", "suffix"):
            affix_scope = om["omen_affix_scope"]
        rule = om.get("omen_roll_rule")
        if rule == "matching_tags" and existing_tags:
            required_pool_tags |= existing_tags
        elif rule == "double_action":
            roll_count = 2
        elif rule == "lowest_ilvl" and existing_mods_detail:
            candidates_to_remove = [
                m
                for m in existing_mods_detail
                if affix_scope is None or m["affix_type"] == affix_scope
            ]
            if candidates_to_remove:
                candidates_to_remove.sort(key=lambda m: (m["req_ilvl"], m["mod_id"]))
                whittling_target = candidates_to_remove[0]
                if "chaos" in cur_meta["entity_id"]:
                    existing_groups.discard(whittling_target["group_id"])
                    if whittling_target.get("exclusion_family"):
                        existing_families.discard(whittling_target["exclusion_family"])

    is_corrupt = "vaal" in cur_meta["entity_id"]
    effective_affix = "corrupted_implicit" if is_corrupt else affix_scope

    pool = query_mod_pool(
        engine,
        base_item_id=req.base_item_id,
        item_class=req.item_class,
        attr_archetype=req.attr_archetype,
        ilvl=req.ilvl,
        min_mod_ilvl=min_mod_ilvl,
        domain="item",
        affix_type=effective_affix,
        required_any_tags=sorted(required_pool_tags) if required_pool_tags else None,
        excluded_groups=sorted(existing_groups),
        excluded_families=sorted(existing_families),
        game_version=version,
    )

    total_weight = pool["filtered_total_weight"]
    candidates = pool["tiers"]

    target_tag_set = {t.lower() for t in req.target_tags if t}
    target_weight = 0
    for c in candidates:
        c["step_prob_pct"] = c["filtered_pool_prob_pct"]
        if target_tag_set and target_tag_set.intersection({t.lower() for t in c["mod_tags"]}):
            target_weight += int(c["weight"])

    single_hit_p = (target_weight / total_weight) if (target_tag_set and total_weight > 0) else None
    step_target_prob_pct: float | None = None
    if single_hit_p is not None:
        combined_p = 1.0 - ((1.0 - single_hit_p) ** roll_count)
        step_target_prob_pct = round(combined_p * 100.0, 4)

    return {
        "game_version": version,
        "item": pool["item"],
        "ilvl": req.ilvl,
        "applied_rules": {
            "currency_id": cur_meta["entity_id"],
            "currency_name": cur_meta.get("canonical_name"),
            "omens": [om["entity_id"] for om in omen_metas],
            "affix_constraint": effective_affix or "prefix_or_suffix",
            "min_mod_ilvl": min_mod_ilvl,
            "forced_or_homogenised_tags": sorted(required_pool_tags),
            "excluded_mod_groups": sorted(existing_groups),
            "excluded_families": sorted(existing_families),
            "roll_count": roll_count,
        },
        "whittling_removed_mod": whittling_target,
        "candidate_pool_weight": total_weight,
        "candidate_count": len(candidates),
        "target_tags": sorted(target_tag_set),
        "target_hit_probability_pct": step_target_prob_pct,
        "candidates": candidates,
    }
