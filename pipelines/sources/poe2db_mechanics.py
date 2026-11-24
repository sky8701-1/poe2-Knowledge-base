"""Mechanic/keyword page collector for poe2db.

Each poe2db mechanic page exposes its description prose in the ``og:description``
meta tag. We fetch a curated list of core mechanics and write each as a Markdown
document with source/version front matter under ``knowledge/mechanics/``.
"""

from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup

from .constants import GAME_VERSION, MECHANIC_SLUGS
from .poe2db import Poe2DbClient

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge" / "mechanics"


def _extract(slug: str, html: str) -> tuple[str, str] | None:
    soup = BeautifulSoup(html, "html.parser")
    og_desc = soup.find("meta", attrs={"property": "og:description"})
    desc = (og_desc.get("content") or "").strip() if og_desc else ""
    if not desc:
        return None
    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        title = og_title["content"].strip()
    else:
        t = soup.find("title")
        title = t.get_text(strip=True).split(" - ")[0].strip() if t else slug.replace("_", " ")
    return title, desc


def collect_mechanics(
    client: Poe2DbClient,
    slugs: list[str] | None = None,
    game_version: str = GAME_VERSION,
) -> list[Path]:
    written: list[Path] = []
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    for slug in slugs or MECHANIC_SLUGS:
        result = client.fetch(slug)
        extracted = _extract(slug, result.html)
        if extracted is None:
            continue
        title, desc = extracted
        front = (
            f"<!-- source: {result.url}\n"
            f"     content_hash: {result.content_hash}\n"
            f"     game_version: {game_version}\n"
            f"     retrieved_at: {result.retrieved_at} -->\n\n"
        )
        body = f"# {title}\n\n{desc}\n"
        path = KNOWLEDGE_DIR / f"{slug.lower()}.md"
        path.write_text(front + body, encoding="utf-8")
        written.append(path)
    return written


def run(client: Poe2DbClient | None = None) -> None:
    c = client or Poe2DbClient()
    for p in collect_mechanics(c):
        print(f"wrote {p}")
