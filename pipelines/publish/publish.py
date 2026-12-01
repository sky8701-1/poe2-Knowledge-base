"""Relational v2 publication orchestration: load bundle -> validate -> import -> docs -> activate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.db import get_engine, metadata
from app.retrieval.sql import current_version
from pipelines.models import BUNDLE_TABLES, RelationalBundle
from pipelines.publish.documents import import_documents
from pipelines.publish.ingest_relational import activate_release, import_bundle

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "normalized" / "v2"


def validate_bundle(bundle: RelationalBundle) -> dict[str, Any]:
    """Cross-validate referential integrity on an already Pydantic-validated bundle."""
    errors: list[str] = []
    known_sources = {s.id for s in bundle.sources}

    def check_source(sid: str | None, ctx: str) -> None:
        if sid and known_sources and sid not in known_sources:
            errors.append(f"{ctx}: unknown source_id {sid!r}")

    for b in bundle.base_items:
        check_source(b.source_id, b.entity_id)
    for u in bundle.unique_items:
        check_source(u.source_id, u.entity_id)
    for c in bundle.currencies:
        check_source(c.source_id, c.entity_id)
    for g in bundle.gems:
        check_source(g.source_id, g.entity_id)
    for t in bundle.mod_tiers:
        check_source(t.source_id, t.mod_id)

    known_groups = {(g.group_id, g.game_version) for g in bundle.mod_groups}
    for t in bundle.mod_tiers:
        if known_groups and (t.group_id, t.game_version) not in known_groups:
            errors.append(f"{t.mod_id}: missing mod_group {t.group_id!r}")

    counts = {name: len(getattr(bundle, name)) for name in BUNDLE_TABLES}
    return {
        "counts": counts,
        "total_rows": sum(counts.values()),
        "error_count": len(errors),
        "errors": errors[:50],
    }


def publish(
    game_version: str,
    league: str | None = None,
    activate: bool = False,
    include_docs: bool = True,
    create_schema: bool = False,
    index_batch: str | None = None,
    data_dir: Path = DATA_DIR,
) -> dict[str, Any]:
    bundle = RelationalBundle.load_dir(data_dir)
    report = validate_bundle(bundle)
    if report["error_count"]:
        for err in report["errors"][:20]:
            print(f"INVALID: {err}")
        raise SystemExit(f"{report['error_count']} referential validation errors; aborting publish")

    engine = get_engine()
    if create_schema:
        metadata.create_all(bind=engine)

    imported = import_bundle(engine, bundle, game_version, league, index_batch)
    docs_imported = import_documents(engine) if include_docs else 0
    if activate:
        activate_release(engine, game_version)

    return {
        "validated": report,
        "imported": imported,
        "documents": docs_imported,
        "current_version": current_version(engine) if activate else None,
    }


def print_report(result: dict[str, Any]) -> None:
    imp = result["imported"]
    non_zero = {k: v for k, v in imp.items() if v}
    print(f"imported:   {non_zero}")
    print(f"documents:  {result.get('documents', 0)}")
    if result.get("current_version"):
        print(f"current:    {result['current_version']}")
