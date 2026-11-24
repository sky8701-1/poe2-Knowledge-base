from pipelines.normalize.normalize import dedupe
from pipelines.validate.validate import validate, validate_record


def test_dedupe_identical_duplicates_collapse() -> None:
    rec = {"entity_id": "x:1", "content": {"a": 1}}
    records = [dict(rec), dict(rec)]
    out, conflicts = dedupe(records)
    assert len(out) == 1
    assert conflicts == []


def test_dedupe_conflicting_duplicates_flagged() -> None:
    a = {"entity_id": "x:1", "content": {"a": 1}, "verification_status": "pending"}
    b = {"entity_id": "x:1", "content": {"a": 2}, "verification_status": "pending"}
    out, conflicts = dedupe([a, b])
    assert len(out) == 1
    assert len(conflicts) == 1
    assert out[0]["verification_status"] == "conflict"


def test_validate_record_required_fields() -> None:
    assert validate_record({}) == [
        "missing entity_id",
        "missing entity_type",
        "missing name",
        "missing game_version",
        "missing content",
        "missing source_ids",
    ]


def test_validate_record_version_and_source() -> None:
    rec = {
        "entity_id": "skill_gem:bone-cage",
        "entity_type": "skill_gem",
        "name": "Bone Cage",
        "game_version": "0.5.5e",
        "content": {},
        "source_ids": ["source:" + "a" * 64],
    }
    assert validate_record(rec, {"source:" + "a" * 64}) == []
    assert validate_record(rec, {"source:" + "b" * 64}) == ["unknown source_id source:" + "a" * 64]


def test_validate_invalid_version() -> None:
    rec = {
        "entity_id": "x:1",
        "entity_type": "skill_gem",
        "name": "X",
        "game_version": "0.5",
        "content": {},
        "source_ids": ["source:" + "a" * 64],
    }
    assert validate_record(rec) == ["invalid game_version '0.5'"]


def test_validate_aggregate() -> None:
    good = {
        "entity_id": "x:1",
        "entity_type": "skill_gem",
        "name": "X",
        "game_version": "0.5.5e",
        "content": {},
        "source_ids": ["source:" + "a" * 64],
    }
    report = validate([good, {}], {"source:" + "a" * 64})
    assert report["total"] == 2
    assert report["valid"] == 1
    assert report["invalid"] == 1
