"""Compatibility re-exports for relational ingestion and release switching."""

from __future__ import annotations

from app.retrieval.sql import current_version
from pipelines.publish.ingest_relational import activate_release, import_bundle

__all__ = ["activate_release", "current_version", "import_bundle"]
