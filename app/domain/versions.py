"""Game version parsing and comparison rules.

PoE2 patch versions follow ``major.minor.patch[letter]``, e.g. ``0.5.5e``.
Hotfix letters iterate *after* the base release: ``0.5.5 < 0.5.5a < 0.5.5b ...``.
"""

from __future__ import annotations

import re
from functools import total_ordering

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)([a-z])?$")


class VersionError(ValueError):
    """Raised when a game version string is not a valid PoE2 version."""


@total_ordering
class GameVersion:
    """An orderable, hashable game version."""

    __slots__ = ("major", "minor", "patch", "letter", "raw")

    def __init__(self, raw: str) -> None:
        m = _VERSION_RE.match(raw)
        if not m:
            raise VersionError(f"invalid game version: {raw!r}")
        self.major = int(m.group(1))
        self.minor = int(m.group(2))
        self.patch = int(m.group(3))
        letter = m.group(4)
        self.letter = letter or ""
        self.raw = raw

    @property
    def key(self) -> tuple[int, int, int, int]:
        """Sortable key; base release ranks below its lettered hotfixes."""
        letter_rank = ord(self.letter) - ord("a") + 1 if self.letter else 0
        return (self.major, self.minor, self.patch, letter_rank)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GameVersion):
            return NotImplemented
        return self.key == other.key

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, GameVersion):
            return NotImplemented
        return self.key < other.key

    def __hash__(self) -> int:
        return hash(self.key)

    def __str__(self) -> str:
        return self.raw

    def __repr__(self) -> str:
        return f"GameVersion({self.raw!r})"


def parse_version(raw: str) -> GameVersion:
    """Parse and validate a game version string."""
    return GameVersion(raw.strip())


def is_valid_version(raw: str) -> bool:
    try:
        GameVersion(raw)
        return True
    except VersionError:
        return False


def latest(versions: list[str]) -> str:
    """Return the highest version string from a list."""
    if not versions:
        raise ValueError("cannot pick latest from empty list")
    return max(parse_version(v) for v in versions).raw
