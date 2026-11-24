"""Publication orchestration: load → dedupe → validate → import → activate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.db import get_engine

from ..normalize.normalize import add_aliases, dedupe
from ..sources.common import read_jsonl
from ..validate.validate import validate
from .ingest import activate_release, current_version, import_records

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "normalized"


def load_records(data_dir: Path = DATA_DIR) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records = read_jsonl(data_dir / "gems.jsonl") + read_jsonl(data_dir / "items.jsonl")
    sources = read_jsonl(data_dir / "sources.jsonl")
    return records, sources


def publish(
    game_version: str,
    league: str | None = None,
    activate: bool = False,
    index_batch: str | None = None,
    data_dir: Path = DATA_DIR,
) -> dict[str, Any]:
    records, sources = load_records(data_dir)
    records, conflicts = dedupe(records)
    records = add_aliases(records)

    source_ids = {s["id"] for s in sources}
    report = validate(records, source_ids)
    if report["invalid"]:
        for inv in report["invalid_records"][:20]:
            print(f"INVALID {inv['entity_id']}: {inv['errors']}")
        raise SystemExit(f"{report['invalid']} invalid records; aborting publish")

    engine = get_engine()
    stats = import_records(engine, records, sources, game_version, league, index_batch)
    if activate:
        activate_release(engine, game_version)

    return {
        "records": len(records),
        "conflicts": len(conflicts),
        "sources": len(sources),
        "validated": report,
        "imported": stats,
        "current_version": current_version(engine) if activate else None,
    }


def print_report(result: dict[str, Any]) -> None:
    print(f"records:    {result['records']}")
    print(f"sources:    {result['sources']}")
    print(f"conflicts:  {result['conflicts']}")
    print(f"validated:  {result['validated']['valid']} valid / {result['validated']['invalid']} invalid")
    if result.get("current_version"):
        print(f"current:    {result['current_version']}")
