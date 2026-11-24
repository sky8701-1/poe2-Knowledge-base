"""Chinese name/alias collection via poe2db zh-CN pages (``/cn/<slug>``).

Each zh-CN page exposes the localized name in ``og:title``.
"""

from __future__ import annotations

from typing import Any

from bs4 import BeautifulSoup

from .common import read_jsonl, write_jsonl
from .poe2db import Poe2DbClient

CN_BASE = "https://poe2db.tw/cn"


def slug_from_url(url: str) -> str | None:
    u = url.strip()
    if u.startswith("/us/"):
        return u[len("/us/"):]
    if u.startswith("http"):
        return u.split("/cn/")[-1] if "/cn/" in u else u.rstrip("/").split("/")[-1]
    return u


def _zh_name(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    og = soup.find("meta", attrs={"property": "og:title"})
    if og and og.get("content"):
        name = og["content"].strip()
        if name and name not in ("首页",):
            return name
    return None


def collect_zh_aliases(
    client: Poe2DbClient,
    records: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Return [{entity_id, alias}] where the zh-CN name differs from the en name."""
    out: list[dict[str, str]] = []
    for rec in records:
        url = rec.get("content", {}).get("url")
        slug = slug_from_url(url) if url else None
        if not slug:
            continue
        r = client.fetch(f"{CN_BASE}/{slug}", kind="thirdparty")
        zh = _zh_name(r.html)
        if zh and zh != rec["name"]:
            out.append({"entity_id": rec["entity_id"], "alias": zh})
    return out


def run(
    client: Poe2DbClient | None = None,
    gems_path: str = "data/normalized/gems.jsonl",
    items_path: str = "data/normalized/items.jsonl",
    out: str = "data/normalized/aliases.jsonl",
) -> None:
    c = client or Poe2DbClient()
    records = read_jsonl(gems_path) + [
        i for i in read_jsonl(items_path) if i.get("entity_type") == "unique_item"
    ]
    aliases = collect_zh_aliases(c, records)
    write_jsonl(out, aliases)
    print(f"wrote {len(aliases)} alias records")
