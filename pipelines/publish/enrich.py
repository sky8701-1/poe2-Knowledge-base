"""Enrichment: gem/unique details, corruption mods, and zh-CN aliases.

Collects enriched records into ``data/normalized/*_full.jsonl`` and merges them
into the DB (idempotent upserts).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.engine import Engine

from app.db import entity, get_engine
from pipelines.publish.ingest import import_records
from pipelines.sources import (
    poe2db_aliases,
    poe2db_corruption,
    poe2db_details,
)
from pipelines.sources.common import read_jsonl, write_jsonl
from pipelines.sources.poe2db import Poe2DbClient

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "normalized"
GAME_VERSION = "0.5.5e"


def collect(client: Poe2DbClient) -> None:
    gems_full = poe2db_details.collect_gem_details(client)
    write_jsonl(DATA_DIR / "gems_full.jsonl", gems_full)
    print(f"gems_full: {len(gems_full)}")

    uniques_full = poe2db_details.collect_unique_details(client)
    write_jsonl(DATA_DIR / "uniques_full.jsonl", uniques_full)
    print(f"uniques_full: {len(uniques_full)}")

    corruption = poe2db_corruption.collect_corruption(client)
    write_jsonl(DATA_DIR / "corruption_mods.jsonl", corruption)
    print(f"corruption_mods: {len(corruption)}")

    aliases = poe2db_aliases.collect_zh_aliases(client, gems_full + uniques_full)
    write_jsonl(DATA_DIR / "aliases.jsonl", aliases)
    print(f"aliases: {len(aliases)}")

    write_jsonl(DATA_DIR / "sources.jsonl", list(client.sources.values()))


def import_enrichment(engine: Engine) -> dict[str, int]:
    gems_full = read_jsonl(DATA_DIR / "gems_full.jsonl")
    uniques_full = read_jsonl(DATA_DIR / "uniques_full.jsonl")
    corruption = read_jsonl(DATA_DIR / "corruption_mods.jsonl")
    aliases = read_jsonl(DATA_DIR / "aliases.jsonl")
    sources = read_jsonl(DATA_DIR / "sources.jsonl")

    stats = import_records(engine, gems_full + uniques_full + corruption, sources, GAME_VERSION, "Runes of Aldur")

    # apply aliases
    with engine.begin() as conn:
        for a in aliases:
            conn.execute(
                entity.update()
                .where(entity.c.id == a["entity_id"])
                .values(aliases=func.array_append(entity.c.aliases, a["alias"]))
            )
    stats["aliases"] = len(aliases)
    return stats


def run_collect(min_interval: float = 0.4) -> None:
    collect(Poe2DbClient(min_interval=min_interval))


def run_import() -> None:
    print(import_enrichment(get_engine()))
