"""Common Pydantic v2 row models and HTML/stat range parsing utilities."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.identifiers import extract_poe2db_slug
from app.domain.versions import is_valid_version

VerificationStatus = Literal["pending", "verified", "conflict"]

# Matches range expressions like (5—8), (5–8), (5 - 8), (-20—-10), (1.2—2.5)
_PAREN_RANGE_RE = re.compile(
    r"([+-]?)\(\s*([+-]?\d+(?:\.\d+)?)\s*(?:—|–|-|to)\s*([+-]?\d+(?:\.\d+)?)\s*\)"
)
_FIXED_NUM_RE = re.compile(r"[+-]?\d+(?:\.\d+)?")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class ParsedStatLine:
    text: str
    min_val_1: float | None = None
    max_val_1: float | None = None
    min_val_2: float | None = None
    max_val_2: float | None = None
    keyword_slugs: list[str] = field(default_factory=list)


def clean_inline_spacing(text: str) -> str:
    """Collapse whitespace and tidy spacing around punctuation/symbols."""
    t = _WHITESPACE_RE.sub(" ", text).strip()
    t = re.sub(r"\s+([%,.:;)])", r"\1", t)
    t = re.sub(r"([(+\-])\s+(?=\d|\()", r"\1", t)
    t = re.sub(r"\(\s+", "(", t)
    t = re.sub(r"\s*([—–])\s*", r"\1", t)
    return t


def parse_stat_html_lines(html_fragment: str) -> list[ParsedStatLine]:
    """Split a ``<br>``-delimited poe2db stat HTML fragment into parsed stat lines."""
    if not html_fragment or not html_fragment.strip():
        return []
    parts = re.split(r"<br\s*/?>", html_fragment, flags=re.IGNORECASE)
    out: list[ParsedStatLine] = []
    for part in parts:
        parsed = parse_single_stat(part)
        if parsed.text:
            out.append(parsed)
    return out


def parse_single_stat(html_or_text: str) -> ParsedStatLine:
    """Extract clean display text, numeric min/max slots, and KeywordPopups slugs."""
    if "<" in html_or_text and ">" in html_or_text:
        soup = BeautifulSoup(html_or_text, "html.parser")
        kw_slugs: list[str] = []
        for a in soup.find_all("a", class_="KeywordPopups"):
            href = a.get("href") or a.get("data-keyword") or ""
            slug = extract_poe2db_slug(href)
            if slug and slug not in kw_slugs:
                kw_slugs.append(slug)
        raw_text = clean_inline_spacing(soup.get_text(" ", strip=True))
    else:
        kw_slugs = []
        raw_text = clean_inline_spacing(html_or_text)

    if not raw_text:
        return ParsedStatLine(text="", keyword_slugs=[])

    ranges: list[tuple[float, float]] = []
    for m in _PAREN_RANGE_RE.finditer(raw_text):
        sign = -1.0 if m.group(1) == "-" and not m.group(2).startswith("-") else 1.0
        lo = float(m.group(2)) * sign
        hi = float(m.group(3)) * sign
        if lo > hi:
            lo, hi = hi, lo
        ranges.append((lo, hi))

    if not ranges:
        nums = [float(n) for n in _FIXED_NUM_RE.findall(raw_text)]
        if len(nums) == 1:
            ranges.append((nums[0], nums[0]))
        elif len(nums) >= 2 and re.search(r"\badds\b.*\bto\b", raw_text, re.IGNORECASE):
            lo, hi = nums[0], nums[1]
            ranges.append((lo, lo))
            ranges.append((hi, hi))
        elif len(nums) >= 1:
            ranges.append((nums[0], nums[0]))

    min1 = ranges[0][0] if len(ranges) >= 1 else None
    max1 = ranges[0][1] if len(ranges) >= 1 else None
    min2 = ranges[1][0] if len(ranges) >= 2 else None
    max2 = ranges[1][1] if len(ranges) >= 2 else None

    return ParsedStatLine(
        text=raw_text,
        min_val_1=min1,
        max_val_1=max1,
        min_val_2=min2,
        max_val_2=max2,
        keyword_slugs=kw_slugs,
    )


class StrictRowModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VersionedRowModel(StrictRowModel):
    game_version: str

    @field_validator("game_version")
    @classmethod
    def _check_version(cls, v: str) -> str:
        if not is_valid_version(v):
            raise ValueError(f"invalid game_version: {v!r}")
        return v


class SourceRecord(StrictRowModel):
    id: str = Field(pattern=r"^source:[0-9a-f]{64}$")
    url: str = Field(min_length=1)
    kind: str = "thirdparty"
    license: str | None = None
    retrieved_at: str
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class EntityRow(StrictRowModel):
    id: str = Field(pattern=r"^[a-z_]+:[a-z0-9._-]+$")
    type: Literal[
        "gem",
        "base_item",
        "unique_item",
        "currency",
        "passive",
        "ascendancy",
        "keyword",
    ]
    poe2db_slug: str | None = None
    canonical_name: str = Field(min_length=1)
    name_zh: str | None = None
    aliases: list[str] = Field(default_factory=list)
    icon_url: str | None = None


class EntityRelationRow(VersionedRowModel):
    from_id: str = Field(pattern=r"^[a-z_]+:[a-z0-9._-]+$")
    rel_type: Literal[
        "grants_skill",
        "recommended_support",
        "mentions_keyword",
        "belongs_to_ascendancy",
        "cultivated_variant_of",
    ]
    to_id: str = Field(pattern=r"^[a-z_]+:[a-z0-9._-]+$")
    ord: int = Field(default=0, ge=0)
    note: str | None = None
    source_id: str | None = None


class AliasRecord(StrictRowModel):
    entity_id: str = Field(pattern=r"^[a-z_]+:[a-z0-9._-]+$")
    name_zh: str | None = None
    aliases: list[str] = Field(default_factory=list)
