"""Application entrypoint.

Phase 0 delivers a runnable empty service: ``GET /healthz`` returns 200.
Query and Q&A endpoints are added in later phases.
"""

from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import router as v1_router

APP_VERSION = "0.1.0"

app = FastAPI(
    title="poe2-knowledge-engine",
    version=APP_VERSION,
    description="PoE2 knowledge base: versioned entities + mechanics retrieval + cited Q&A.",
)

app.include_router(v1_router)


@app.get("/healthz", tags=["health"])
def healthz() -> dict[str, str]:
    return {"status": "ok", "app": "poe2-knowledge-engine", "version": APP_VERSION}
