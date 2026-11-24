"""Patch notes page to Markdown converter for poe2db."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from .constants import GAME_VERSION, PATCH_NOTE_SLUGS
from .poe2db import Poe2DbClient

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge" / "patch_notes"


def html_to_markdown(html: str, title: str) -> str:
    """Convert a poe2db patch-note page body to Markdown.

    Walks the elements between the ``<h1>`` title and the trailing ``<hr>``,
    converting headings and bullet lists.
    """
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    lines: list[str] = [f"# {title}"]
    if h1 is None:
        return "\n".join(lines)

    for el in h1.find_all_next(limit=200):
        if not isinstance(el, Tag):
            continue
        if el.name == "hr":
            break
        if el.name in ("h2", "h3", "h4", "h5", "h6"):
            level = int(el.name[1])
            text = el.get_text(" ", strip=True)
            if text and text.lower() not in ("edit",):
                lines.append(f"\n{'#' * min(level + 1, 4)} {text}")
        elif el.name == "li":
            lines.append(f"- {el.get_text(' ', strip=True)}")
    return "\n".join(lines)


def slug_to_title(slug: str) -> str:
    return slug.removeprefix("Version_").replace("_", ".")


def collect_patch_notes(
    client: Poe2DbClient,
    slugs: list[str] | None = None,
    game_version: str = GAME_VERSION,
) -> list[Path]:
    written: list[Path] = []
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    for slug in slugs or PATCH_NOTE_SLUGS:
        result = client.fetch(slug)
        title = slug_to_title(slug)
        md = html_to_markdown(result.html, f"{title} Patch Notes")
        # front matter: source + version + retrieved time
        front = (
            f"<!-- source: {result.url}\n"
            f"     content_hash: {result.content_hash}\n"
            f"     game_version: {game_version}\n"
            f"     retrieved_at: {result.retrieved_at} -->\n\n"
        )
        path = KNOWLEDGE_DIR / f"{title}.md"
        path.write_text(front + md + "\n", encoding="utf-8")
        written.append(path)
    return written


def run(client: Poe2DbClient | None = None) -> None:
    c = client or Poe2DbClient()
    paths = collect_patch_notes(c)
    for p in paths:
        print(f"wrote {p}")
