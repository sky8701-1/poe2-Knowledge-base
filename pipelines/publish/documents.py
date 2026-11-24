"""Load knowledge Markdown into the document/document_chunk tables.

Reads ``knowledge/mechanics/*.md`` and ``knowledge/patch_notes/*.md``, parses the
source/version front matter, chunks by Markdown heading, and upserts into the
existing ``document``/``document_chunk``/``source`` tables (no FTS/vector index).
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from app.db import document, document_chunk, source

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"

_FRONT_RE = re.compile(r"<!--\s*(.*?)\s*-->", re.S)
_KINDS = {"mechanics": "mechanic", "patch_notes": "patch_note"}


def parse_front_matter(md: str) -> tuple[dict[str, str], str]:
    m = _FRONT_RE.match(md)
    meta: dict[str, str] = {}
    body = md
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        body = md[m.end():].strip()
    return meta, body


def chunk_markdown(md: str) -> list[dict[str, str | None]]:
    chunks: list[dict[str, str | None]] = []
    heading: str | None = None
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            chunks.append({"heading": heading, "text": text})

    for line in md.splitlines():
        if line.startswith("#"):
            flush()
            heading = line.lstrip("#").strip()
            buf = []
        else:
            buf.append(line)
    flush()
    return chunks


def load_documents() -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for subdir, kind in _KINDS.items():
        d = KNOWLEDGE_DIR / subdir
        if not d.exists():
            continue
        for p in sorted(d.glob("*.md")):
            raw = p.read_text(encoding="utf-8")
            meta, body = parse_front_matter(raw)
            docs.append(
                {
                    "kind": kind,
                    "slug": p.stem,
                    "title": meta.get("title") or p.stem.replace("_", " "),
                    "game_version": meta.get("game_version", "0.5.5e"),
                    "source_url": meta.get("source"),
                    "content_hash": meta.get("content_hash"),
                    "retrieved_at": meta.get("retrieved_at"),
                    "sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                    "path": str(p.relative_to(KNOWLEDGE_DIR.parent)),
                    "chunks": chunk_markdown(body),
                }
            )
    return docs


def import_documents(engine: Engine) -> int:
    docs = load_documents()
    with engine.begin() as conn:
        for d in docs:
            sid = None
            if d["content_hash"]:
                sid = f"source:{d['content_hash']}"
                conn.execute(
                    pg_insert(source)
                    .values(
                        id=sid,
                        url=d["source_url"],
                        kind="thirdparty",
                        license=None,
                        retrieved_at=datetime.fromisoformat(d["retrieved_at"])
                        if d["retrieved_at"]
                        else datetime.now(),
                        content_hash=d["content_hash"],
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

            doc_id = f"doc:{d['kind']}:{d['slug']}"
            conn.execute(
                pg_insert(document)
                .values(
                    id=doc_id,
                    slug=d["slug"],
                    lang="en",
                    kind=d["kind"],
                    game_version=d["game_version"],
                    path=d["path"],
                    sha256=d["sha256"],
                    title=d["title"],
                )
                .on_conflict_do_update(
                    index_elements=["id"],
                    set_={"sha256": d["sha256"], "title": d["title"], "game_version": d["game_version"]},
                )
            )

            conn.execute(document_chunk.delete().where(document_chunk.c.document_id == doc_id))
            for i, c in enumerate(d["chunks"]):
                conn.execute(
                    document_chunk.insert().values(
                        document_id=doc_id,
                        ord=i,
                        heading=c["heading"],
                        text=c["text"],
                        game_version=d["game_version"],
                        source_id=sid,
                    )
                )
    return len(docs)
