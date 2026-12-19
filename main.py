"""AutoPSY FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .ai.registry import provider_summary
from .config import ROOT_DIR, get_settings
from .database import init_db
from .routers import analysis, audit, cases, evidence, query, reports
from .services.indexing import chroma_available

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("autopsy")

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    init_db()
    yield


app = FastAPI(
    title="AutoPSY",
    description="AI-assisted digital evidence analysis — Proof. Sources. You decide.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(cases.router)
app.include_router(evidence.router)
app.include_router(query.router)
app.include_router(analysis.router)
app.include_router(reports.router)
app.include_router(audit.router)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "service": "AutoPSY",
        "abstention_threshold": settings.abstention_threshold,
        "retrieval": {
            "semantic_top_k": settings.top_k_semantic,
            "bm25_top_k": settings.top_k_bm25,
            "final_top_k": settings.top_k_final,
        },
        "providers": provider_summary(settings),
        "chroma_available": chroma_available(),
    }


# ---- Serve the built frontend (frontend/dist) when available ----------------
FRONTEND_DIST = (ROOT_DIR / "frontend" / "dist").resolve()
if (FRONTEND_DIST / "index.html").exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str, request: Request):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST)):
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))

else:

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "service": "AutoPSY API",
            "message": "Frontend build not found. Run `npm run dev` in frontend/ or `npm run build` to serve the UI from FastAPI.",
            "docs": "/docs",
        }
