"""Chinese (zh-CN) canonical name & alias collector across Phase A and Phase B domains.

Because v2 entity IDs are anchored on ``<entity_type>:<poe2db_slug>`` and ``/cn/<Page>``
uses the exact same item href slugs as ``/us/<Page>``, aliases align deterministically
without requiring a live DB lookup during collection.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from app.domain.identifiers import poe2db_entity_id
from pipelines.models import AliasRecord, RelationalBundle, SourceRecord
from pipelines.sources.constants import BASE_ITEM_PAGES
from pipelines.sources.poe2db import FetchResult, Poe2DbClient

CN_BASE = "https://poe2db.tw/cn"

CN_CURRENCY_PAGES: list[str] = [
    "Stackable_Currency",
    "Essence",
    "Omen",
    "Runes",
    "Catalysts",
    "Liquid_Emotions",
]


def parse_cn_list_aliases(
    html: str,
    entity_type: str,
    source: FetchResult,
) -> RelationalBundle:
    """Extract ``(entity_id -> name_zh)`` mappings from any poe2db ``/cn/`` list page."""
    soup = BeautifulSoup(html, "html.parser")
    bundle = RelationalBundle(
        sources=[
            SourceRecord(
                id=f"source:{source.content_hash}",
                url=source.url,
                kind="thirdparty",
                retrieved_at=source.retrieved_at,
                content_hash=source.content_hash,
            )
        ]
    )
    seen: set[str] = set()

    if entity_type == "unique_item":
        for card in soup.find_all("a", class_="UniqueItem"):
            nm = card.find(class_="uniqueName")
            zh = nm.get_text(strip=True) if nm else ""
            href = card.get("href", "")
            if not zh or not href:
                continue
            eid = poe2db_entity_id("unique_item", href)
            if eid not in seen:
                seen.add(eid)
                bundle.aliases.append(AliasRecord(entity_id=eid, name_zh=zh, aliases=[zh]))
        return bundle

    if entity_type == "gem":
        selector = soup.find_all("a", class_=re.compile(r"^gem_(blue|green|red|white)$"))
    else:
        selector = [
            a
            for card in soup.select("div.d-flex.border-top")
            for a in card.find_all("a", href=True)[:2]
        ]

    for a in selector:
        if a.find("img") is not None:
            continue
        zh = a.get_text(strip=True)
        href = a.get("href", "")
        if not zh or not href or href.startswith("#") or "poedb.tw" in href:
            continue
        eid = poe2db_entity_id(entity_type, href)
        if eid not in seen:
            seen.add(eid)
            bundle.aliases.append(AliasRecord(entity_id=eid, name_zh=zh, aliases=[zh]))

    return bundle


def collect_cn_aliases(
    client: Poe2DbClient,
    phase: str = "A",
) -> RelationalBundle:
    out = RelationalBundle()
    if phase in ("A", "all"):
        for slug, _ in BASE_ITEM_PAGES:
            res = client.fetch(f"{CN_BASE}/{slug}")
            out.merge(parse_cn_list_aliases(res.html, "base_item", res))
        for slug in CN_CURRENCY_PAGES:
            res = client.fetch(f"{CN_BASE}/{slug}")
            out.merge(parse_cn_list_aliases(res.html, "currency", res))
    if phase in ("B", "all"):
        for slug in ("Skill_Gems", "Support_Gems", "Spirit_Gems"):
            res = client.fetch(f"{CN_BASE}/{slug}")
            out.merge(parse_cn_list_aliases(res.html, "gem", res))
        res_u = client.fetch(f"{CN_BASE}/Unique_item")
        out.merge(parse_cn_list_aliases(res_u.html, "unique_item", res_u))
        for slug in ("Keystone", "Notable"):
            res_p = client.fetch(f"{CN_BASE}/{slug}")
            out.merge(parse_cn_list_aliases(res_p.html, "passive", res_p))
    return out
