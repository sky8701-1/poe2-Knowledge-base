"""Entity identifier generation (stable business IDs).

IDs are ``<entity_type>:<slug>``, e.g. ``skill_gem:contagion``. The slug is a
normalized form of the canonical name and is stable across game versions.
"""

from __future__ import annotations

import re
import unicodedata

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_MULTI_DASH = re.compile(r"-+")


def slugify(name: str) -> str:
    """Lowercase, strip diacritics, collapse non-alphanumerics to hyphens."""
    nfkd = unicodedata.normalize("NFKD", name)
    ascii_name = "".join(c for c in nfkd if not unicodedata.combining(c))
    s = ascii_name.lower().replace("'", "").replace("&", " and ")
    s = _SLUG_RE.sub("-", s).strip("-")
    return _MULTI_DASH.sub("-", s)


def entity_id(entity_type: str, name: str) -> str:
    """Return the stable business ID for an entity."""
    return f"{entity_type}:{slugify(name)}"
