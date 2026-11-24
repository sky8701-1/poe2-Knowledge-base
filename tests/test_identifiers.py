from app.domain.identifiers import entity_id, slugify


def test_slugify_basic() -> None:
    assert slugify("Bone Cage") == "bone-cage"
    assert slugify("Brynhand's Mark") == "brynhands-mark"
    assert slugify("Prolonged Duration III") == "prolonged-duration-iii"


def test_slugify_unicode() -> None:
    assert slugify("Mjölner") == "mjolner"


def test_entity_id() -> None:
    assert entity_id("skill_gem", "Bone Cage") == "skill_gem:bone-cage"
    assert entity_id("unique_item", "Brynhand's Mark") == "unique_item:brynhands-mark"
