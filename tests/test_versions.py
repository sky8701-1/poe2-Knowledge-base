from app.domain.versions import (
    GameVersion,
    VersionError,
    is_valid_version,
    latest,
    parse_version,
)


def test_parse_valid() -> None:
    v = parse_version("0.5.5e")
    assert (v.major, v.minor, v.patch, v.letter) == (0, 5, 5, "e")


def test_hotfix_letter_orders_after_base() -> None:
    assert parse_version("0.5.5") < parse_version("0.5.5a")
    assert parse_version("0.5.5d") < parse_version("0.5.5e")


def test_cross_patch_ordering() -> None:
    assert parse_version("0.5.4") < parse_version("0.5.5")
    assert parse_version("0.5.5e") < parse_version("1.0.0")


def test_invalid_versions() -> None:
    for bad in ("", "0.5", "v0.5.5", "0.5.5E", "0.5.5ee", "0.5.5 "):
        assert not is_valid_version(bad)


def test_latest() -> None:
    assert latest(["0.5.5b", "0.5.5", "0.5.5e", "0.5.4"]) == "0.5.5e"
