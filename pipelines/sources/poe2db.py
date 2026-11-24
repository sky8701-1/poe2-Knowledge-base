"""poe2db.tw collection client.

Rate-limited fetcher with on-disk raw snapshot caching and content hashing.
Raw snapshots land in ``data/raw/`` (git-ignored); only normalized facts and
source hashes are committed.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE_URL = "https://poe2db.tw/us"
DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124 Safari/537.36 poe2-knowledge-engine/0.1"
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "raw"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class FetchResult:
    url: str
    html: str
    content_hash: str
    retrieved_at: str
    cached: bool


class Poe2DbClient:
    """Fetch poe2db pages with throttling, retries, and disk caching."""

    def __init__(
        self,
        min_interval: float = 1.2,
        timeout: float = 30.0,
        max_retries: int = 3,
        raw_dir: Path = RAW_DIR,
        max_age: float | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self.min_interval = min_interval
        self.timeout = timeout
        self.max_retries = max_retries
        self.raw_dir = Path(raw_dir)
        self.max_age = max_age
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers["User-Agent"] = DEFAULT_UA
        self._last_fetch = 0.0
        self.sources: dict[str, dict] = {}  # source id -> source record
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    # -- URL handling -------------------------------------------------------
    def resolve_url(self, slug_or_url: str) -> str:
        if slug_or_url.startswith("http"):
            return slug_or_url
        s = slug_or_url.lstrip("/")
        # Already-prefixed paths like "/us/Contagion" or "/cn/Contagion".
        if s.startswith(("us/", "cn/")):
            return f"https://poe2db.tw/{s}"
        return f"{self.base_url}/{s}"

    @staticmethod
    def cache_key(url: str) -> str:
        # slug-ish key: strip protocol/host and unsafe filename chars
        path = url.split("poe2db.tw/", 1)[-1].strip("/")
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in path)
        return safe or "index"

    def _html_path(self, url: str) -> Path:
        return self.raw_dir / f"{self.cache_key(url)}.html"

    def _meta_path(self, url: str) -> Path:
        return self.raw_dir / f"{self.cache_key(url)}.json"

    # -- fetch --------------------------------------------------------------
    def fetch(self, slug_or_url: str, kind: str = "thirdparty") -> FetchResult:
        url = self.resolve_url(slug_or_url)
        cached = self._read_cache(url)
        if cached is not None:
            self._record_source(cached, kind)
            return cached

        self._throttle()
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self.session.get(url, timeout=self.timeout)
                resp.raise_for_status()
                html = resp.text
                data = html.encode("utf-8")
                result = FetchResult(
                    url=url,
                    html=html,
                    content_hash=sha256_hex(data),
                    retrieved_at=_now_iso(),
                    cached=False,
                )
                self._write_cache(result, data, kind)
                self._record_source(result, kind)
                return result
            except requests.RequestException as exc:  # pragma: no cover - network
                last_err = exc
                time.sleep(min(2.0 * (attempt + 1), 10.0))
        raise RuntimeError(f"failed to fetch {url}: {last_err}")

    def _record_source(self, result: FetchResult, kind: str) -> None:
        sid = f"source:{result.content_hash}"
        self.sources.setdefault(
            sid,
            {
                "id": sid,
                "url": result.url,
                "kind": kind,
                "license": None,
                "retrieved_at": result.retrieved_at,
                "content_hash": result.content_hash,
            },
        )

    def _throttle(self) -> None:
        wait = self.min_interval - (time.monotonic() - self._last_fetch)
        if wait > 0:
            time.sleep(wait)
        self._last_fetch = time.monotonic()

    def _read_cache(self, url: str) -> FetchResult | None:
        meta_path = self._meta_path(url)
        html_path = self._html_path(url)
        if not (meta_path.exists() and html_path.exists()):
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            retrieved = datetime.fromisoformat(meta["retrieved_at"])
            if self.max_age is not None:
                age = (datetime.now(timezone.utc) - retrieved).total_seconds()
                if age > self.max_age:
                    return None
            html = html_path.read_text(encoding="utf-8")
            return FetchResult(
                url=url,
                html=html,
                content_hash=meta["content_hash"],
                retrieved_at=meta["retrieved_at"],
                cached=True,
            )
        except (OSError, ValueError, KeyError):
            return None

    def _write_cache(self, result: FetchResult, data: bytes, kind: str) -> None:
        meta = {
            "url": result.url,
            "kind": kind,
            "content_hash": result.content_hash,
            "retrieved_at": result.retrieved_at,
        }
        self._html_path(result.url).write_bytes(data)
        self._meta_path(result.url).write_text(json.dumps(meta, indent=2), encoding="utf-8")
