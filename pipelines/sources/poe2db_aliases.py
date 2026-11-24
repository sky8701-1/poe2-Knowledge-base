"""Chinese name/alias collection via poe2db zh-CN LIST pages (fast).

The zh-CN list pages (``/cn/Skill_Gems`` etc.) contain every localized name in a
single page, so we fetch 4 pages instead of one per entity.
"""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.engine import Engine

from app.db import entity
from app.domain.identifiers import slugify
from .common import write_jsonl
from .poe2db import Poe2DbClient

CN_BASE = "https://poe2db.tw/cn"
_GEM_PAGES = [("Skill_Gems", "skill_gem"), ("Support_Gems", "support_gem"), ("Spirit_Gems", "spirit_gem")]


def _existing(engine: Engine) -> dict[str, str]:
    with engine.connect() as conn:
        return {r.id: r.canonical_name for r in conn.execute(select(entity)).all()}


def collect_aliases_list(client: Poe2DbClient, engine: Engine) -> list[dict[str, str]]:
    existing = _existing(engine)
    aliases: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(eid: str, zh: str) -> None:
        en = existing.get(eid)
        if en is None or zh == en:
            return
        if eid not in seen:
            seen.add(eid)
            aliases.append({"entity_id": eid, "alias": zh})

    # gems
    for page, type_ in _GEM_PAGES:
        r = client.fetch(f"{CN_BASE}/{page}")
        soup = BeautifulSoup(r.html, "html.parser")
        for a in soup.find_all("a", class_=re.compile(r"^gem_(blue|green|red)$")):
            if a.find("img") is not None:
                continue
            zh = a.get_text(strip=True)
            href = a.get("href", "")
            if not zh or not href:
                continue
            slug = href.rstrip("/").split("/")[-1]
            add(f"{type_}:{slugify(slug)}", zh)

    # unique items
    r = client.fetch(f"{CN_BASE}/Unique_item")
    soup = BeautifulSoup(r.html, "html.parser")
    for card in soup.find_all("a", class_="UniqueItem"):
        nm = card.find(class_="uniqueName")
        if nm is None:
            continue
        zh = nm.get_text(strip=True)
        href = card.get("href", "")
        if not zh or not href:
            continue
        slug = href.rstrip("/").split("/")[-1]
        add(f"unique_item:{slugify(slug)}", zh)

    return aliases


def run_list(client: Poe2DbClient | None = None, engine: Engine | None = None, out: str = "data/normalized/aliases.jsonl") -> None:
    from app.db import get_engine
    c = client or Poe2DbClient(min_interval=0.2)
    e = engine or get_engine()
    aliases = collect_aliases_list(c, e)
    write_jsonl(out, aliases)
    print(f"wrote {len(aliases)} alias records")
