"""Shared helpers for source collectors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.domain.identifiers import entity_id

from .poe2db import FetchResult

NORMALIZED_DIR = Path(__file__).resolve().parents[2] / "data" / "normalized"


def build_entity_record(
    entity_type: str,
    name: str,
    content: dict[str, Any],
    source: FetchResult,
    game_version: str,
) -> dict[str, Any]:
    """Build an entity_revision-shaped normalized record."""
    return {
        "entity_id": entity_id(entity_type, name),
        "entity_type": entity_type,
        "name": name,
        "game_version": game_version,
        "schema_version": 1,
        "source_ids": [f"source:{source.content_hash}"],
        "retrieved_at": source.retrieved_at,
        "verification_status": "pending",
        "content": content,
    }


def write_jsonl(path: Path | str, records: list[dict[str, Any]]) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return p


def read_jsonl(path: Path | str) -> list[dict[str, Any]]:
    p = Path(path)
    records: list[dict[str, Any]] = []
    if not p.exists():
        return records
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records
