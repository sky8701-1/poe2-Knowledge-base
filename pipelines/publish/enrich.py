"""Enrichment: gem/unique details, corruption mods, and zh-CN aliases.

Parallelized collection (thread pool with per-thread clients) then idempotent
merge into the DB.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.engine import Engine

from app.db import entity, get_engine
from pipelines.publish.ingest import import_records
from pipelines.sources.poe2db import Poe2DbClient
from pipelines.sources.poe2db_aliases import _zh_name, slug_from_url
from pipelines.sources.poe2db_corruption import collect_corruption
from pipelines.sources.poe2db_details import parse_gem_detail, parse_unique_detail
from pipelines.sources.common import read_jsonl, write_jsonl

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "normalized"
GAME_VERSION = "0.5.5e"

_local = threading.local()
_all_clients: list[Poe2DbClient] = []
_clients_lock = threading.Lock()


def _client() -> Poe2DbClient:
    if not hasattr(_local, "client"):
        _local.client = Poe2DbClient(min_interval=0.05)
        with _clients_lock:
            _all_clients.append(_local.client)
    return _local.client


def _enrich_gem(g: dict[str, Any]) -> dict[str, Any]:
    url = g["content"].get("url")
    if not url:
        return g
    r = _client().fetch(url)
    detail = parse_gem_detail(r.html)
    content = dict(g["content"])
    content.update({k: v for k, v in detail.items() if k not in ("level_min", "level_max")})
    if not content.get("tags") and detail["tags"]:
        content["tags"] = detail["tags"]
    if content.get("level_requirement") is None and detail.get("level_min") is not None:
        content["level_requirement"] = detail["level_min"]
    g2 = dict(g)
    g2["content"] = content
    g2["source_ids"] = sorted(set(g["source_ids"] + [f"source:{r.content_hash}"]))
    return g2


def _enrich_unique(it: dict[str, Any]) -> dict[str, Any]:
    url = it["content"].get("url")
    if not url:
        return it
    r = _client().fetch(url)
    detail = parse_unique_detail(r.html)
    content = dict(it["content"])
    content.update(detail)
    i2 = dict(it)
    i2["content"] = content
    i2["source_ids"] = sorted(set(it["source_ids"] + [f"source:{r.content_hash}"]))
    return i2


def _zh_alias(rec: dict[str, Any]) -> dict[str, str] | None:
    url = rec.get("content", {}).get("url")
    slug = slug_from_url(url) if url else None
    if not slug:
        return None
    r = _client().fetch(f"https://poe2db.tw/cn/{slug}")
    zh = _zh_name(r.html)
    if zh and zh != rec["name"]:
        return {"entity_id": rec["entity_id"], "alias": zh}
    return None


def _merged_sources() -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    with _clients_lock:
        clients = list(_all_clients)
    for c in clients:
        merged.update(c.sources)
    return list(merged.values())


def collect(workers: int = 5) -> None:
    gems = read_jsonl(DATA_DIR / "gems.jsonl")
    uniques = [i for i in read_jsonl(DATA_DIR / "items.jsonl") if i.get("entity_type") == "unique_item"]

    with ThreadPoolExecutor(max_workers=workers) as ex:
        gems_full = list(ex.map(_enrich_gem, gems))
    write_jsonl(DATA_DIR / "gems_full.jsonl", gems_full)
    print(f"gems_full: {len(gems_full)}")

    with ThreadPoolExecutor(max_workers=workers) as ex:
        uniques_full = list(ex.map(_enrich_unique, uniques))
    write_jsonl(DATA_DIR / "uniques_full.jsonl", uniques_full)
    print(f"uniques_full: {len(uniques_full)}")

    corruption = collect_corruption(Poe2DbClient(min_interval=0.0))
    write_jsonl(DATA_DIR / "corruption_mods.jsonl", corruption)
    print(f"corruption_mods: {len(corruption)}")

    with ThreadPoolExecutor(max_workers=workers) as ex:
        aliases = [a for a in ex.map(_zh_alias, gems_full + uniques_full) if a]
    write_jsonl(DATA_DIR / "aliases.jsonl", aliases)
    print(f"aliases: {len(aliases)}")

    write_jsonl(DATA_DIR / "sources.jsonl", _merged_sources())
    print(f"sources: {len(_merged_sources())}")


def import_enrichment(engine: Engine) -> dict[str, int]:
    gems_full = read_jsonl(DATA_DIR / "gems_full.jsonl")
    uniques_full = read_jsonl(DATA_DIR / "uniques_full.jsonl")
    corruption = read_jsonl(DATA_DIR / "corruption_mods.jsonl")
    aliases = read_jsonl(DATA_DIR / "aliases.jsonl")
    sources = read_jsonl(DATA_DIR / "sources.jsonl")

    stats = import_records(engine, gems_full + uniques_full + corruption, sources, GAME_VERSION, "Runes of Aldur")

    with engine.begin() as conn:
        for a in aliases:
            conn.execute(
                entity.update()
                .where(entity.c.id == a["entity_id"])
                .values(aliases=func.array_append(entity.c.aliases, a["alias"]))
            )
    stats["aliases"] = len(aliases)
    return stats


def run_collect(workers: int = 5) -> None:
    collect(workers)


def run_import() -> None:
    print(import_enrichment(get_engine()))
