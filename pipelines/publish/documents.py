"""Load knowledge Markdown into the document/document_chunk tables.

Reads ``knowledge/mechanics/*.md`` and ``knowledge/patch_notes/*.md``, parses the
source/version front matter, chunks by H1/H2/H3 Markdown headings (or paragraph
groups for long single-heading pages), and upserts idempotently into
``document``/``document_chunk``/``source`` on both PostgreSQL and SQLite.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.db import document, document_chunk, source

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"

_FRONT_RE = re.compile(r"<!--\s*(.*?)\s*-->", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$")
_KINDS = {"mechanics": "mechanic", "patch_notes": "patch_note"}


def _dialect_insert(conn: Connection, table):
    if conn.dialect.name == "sqlite":
        return sqlite_insert(table)
    return pg_insert(table)


def parse_front_matter(md: str) -> tuple[dict[str, str], str]:
    m = _FRONT_RE.match(md)
    meta: dict[str, str] = {}
    body = md
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        body = md[m.end() :].strip()
    return meta, body


def chunk_markdown(md: str, max_chars: int = 1200) -> list[dict[str, str | None]]:
    """Split Markdown by H1/H2/H3 headings and further split oversized sections."""
    chunks: list[dict[str, str | None]] = []
    heading: str | None = None
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if not text:
            return
        if len(text) <= max_chars:
            chunks.append({"heading": heading, "text": text})
            return
        # Sub-split long single-heading documents (e.g. patch notes) by paragraphs
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        sub_buf: list[str] = []
        sub_len = 0
        for p in paras:
            if sub_buf and sub_len + len(p) + 2 > max_chars:
                chunks.append({"heading": heading, "text": "\n\n".join(sub_buf)})
                sub_buf = [p]
                sub_len = len(p)
            else:
                sub_buf.append(p)
                sub_len += len(p) + 2
        if sub_buf:
            chunks.append({"heading": heading, "text": "\n\n".join(sub_buf)})

    for line in md.splitlines():
        hm = _HEADING_RE.match(line)
        if hm:
            flush()
            heading = hm.group(2).strip()
            buf = []
        else:
            buf.append(line)
    flush()
    return chunks


def load_documents(knowledge_dir: Path = KNOWLEDGE_DIR) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for subdir, kind in _KINDS.items():
        d = knowledge_dir / subdir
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
                    "path": str(p.relative_to(knowledge_dir.parent)),
                    "chunks": chunk_markdown(body),
                }
            )
    return docs


def import_documents(engine: Engine, knowledge_dir: Path = KNOWLEDGE_DIR) -> int:
    docs = load_documents(knowledge_dir)
    with engine.begin() as conn:
        for d in docs:
            sid = None
            if d["content_hash"]:
                sid = f"source:{d['content_hash']}"
                conn.execute(
                    _dialect_insert(conn, source)
                    .values(
                        id=sid,
                        url=d["source_url"] or f"local://{d['path']}",
                        kind="thirdparty",
                        license=None,
                        retrieved_at=datetime.fromisoformat(d["retrieved_at"])
                        if d["retrieved_at"]
                        else datetime.now(UTC),
                        content_hash=d["content_hash"],
                    )
                    .on_conflict_do_nothing(index_elements=["id"])
                )

            doc_id = f"doc:{d['kind']}:{d['slug']}"
            conn.execute(
                _dialect_insert(conn, document)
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
                    set_={
                        "sha256": d["sha256"],
                        "title": d["title"],
                        "game_version": d["game_version"],
                    },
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
