"""Validation: completeness, version, and source checks on normalized records."""

from __future__ import annotations

from typing import Any

from app.domain.versions import is_valid_version


def validate_record(rec: dict[str, Any], known_source_ids: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if not rec.get("entity_id"):
        errors.append("missing entity_id")
    if not rec.get("entity_type"):
        errors.append("missing entity_type")
    if not rec.get("name"):
        errors.append("missing name")
    if not rec.get("game_version"):
        errors.append("missing game_version")
    elif not is_valid_version(rec["game_version"]):
        errors.append(f"invalid game_version {rec['game_version']!r}")
    if "content" not in rec:
        errors.append("missing content")
    source_ids = rec.get("source_ids")
    if not source_ids:
        errors.append("missing source_ids")
    elif known_source_ids is not None:
        for sid in source_ids:
            if sid not in known_source_ids:
                errors.append(f"unknown source_id {sid}")
    if rec.get("verification_status") not in (None, "pending", "verified", "conflict"):
        errors.append(f"invalid verification_status {rec.get('verification_status')!r}")
    return errors


def validate(
    records: list[dict[str, Any]],
    known_source_ids: set[str] | None = None,
) -> dict[str, Any]:
    invalid: list[dict[str, Any]] = []
    for rec in records:
        errors = validate_record(rec, known_source_ids)
        if errors:
            invalid.append({"entity_id": rec.get("entity_id"), "name": rec.get("name"), "errors": errors})
    return {
        "total": len(records),
        "valid": len(records) - len(invalid),
        "invalid": len(invalid),
        "invalid_records": invalid,
    }
