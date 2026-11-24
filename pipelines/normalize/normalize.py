"""Normalization: cross-page dedup and alias extraction.

The collectors already emit entity_revision-shaped records. Normalization here
resolves duplicates that arise when the same entity is listed on multiple
source pages (e.g. a base item listed in two category pages).
"""

from __future__ import annotations

from typing import Any


def dedupe(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep one record per entity_id; report conflicting duplicates.

    A duplicate with differing ``content`` marks the kept record as ``conflict``
    and is returned in the conflicts list for human review.
    """
    by_id: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    for rec in records:
        eid = rec["entity_id"]
        if eid not in by_id:
            by_id[eid] = rec
            continue
        prev = by_id[eid]
        if prev["content"] != rec["content"]:
            conflicts.append({"entity_id": eid, "kept": prev, "dropped": rec})
            prev["verification_status"] = "conflict"
    return list(by_id.values()), conflicts


def add_aliases(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach alias lists (empty in v1; Chinese aliases land in a later phase)."""
    for rec in records:
        rec.setdefault("aliases", [])
    return records
