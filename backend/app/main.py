"""Naropel ERP - FastAPI uygulamasi."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .resources import forms_router, router as resources_router
from .routers import core, operations, pdfs, quotes
from .seed import init_db

FRONTEND_DIST = os.environ.get("NAROPEL_FRONTEND",
                               os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Naropel ERP", version="0.1.0", lifespan=lifespan)
for r in (core.router, resources_router, forms_router, quotes.router, operations.router, pdfs.router):
    app.include_router(r)

try:
    from .routers import cable  # noqa: E402  kablo modulu (hesap motoru)
    app.include_router(cable.router)
except ImportError:  # pragma: no cover
    pass


@app.get("/api/health")
def health():
    return {"ok": True, "app": "Naropel ERP"}


if os.path.isdir(FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = os.path.join(FRONTEND_DIST, path)
        if path and os.path.isfile(f):
            return FileResponse(f)
        return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))
