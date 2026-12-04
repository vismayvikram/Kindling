"""FastAPI application entry point for Kindling."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import init_db
from app.routes.api import router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: initialize database on startup."""
    init_db()
    yield


app = FastAPI(
    title="Kindling API",
    description="Kindling: Research Paper-to-Code Trust Verdicts and Orphan Board",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS for Vite dev server origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routes
app.include_router(router)


@app.get("/api/health")
def health_check():
    """Health check endpoint."""
    settings = get_settings()
    return {
        "status": "ok",
        "app": "Kindling",
        "offline": settings.OFFLINE,
    }


@app.get("/api/status")
def system_status():
    """System status and configuration readiness check (secrets redacted/boolean)."""
    settings = get_settings()
    return {
        "offline": settings.OFFLINE,
        "has_openalex_key": bool(settings.OPENALEX_API_KEY),
        "has_github_token": bool(settings.GITHUB_TOKEN),
        "has_llm_key": bool(settings.LLM_API_KEY),
        "openalex_cache_ttl_days": settings.OPENALEX_CACHE_TTL_DAYS,
        "github_cache_ttl_hours": settings.GITHUB_CACHE_TTL_HOURS,
    }


# Serve Vite React build if dist exists with SPA fallback
dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
    if (dist_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="assets")

    @app.get("/{full_path:path}", response_class=HTMLResponse)
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return HTMLResponse(status_code=404, content="Not Found")
        target_file = dist_dir / full_path
        if full_path and target_file.is_file():
            return FileResponse(target_file)
        return HTMLResponse(content=(dist_dir / "index.html").read_text(encoding="utf-8"))
else:
    @app.get("/", response_class=HTMLResponse)
    def fallback_placeholder():
        return """
        <!DOCTYPE html>
        <html>
          <head>
            <title>Kindling | Phase 1 Placeholder</title>
            <style>
              body { background: #0b0f19; color: #f8fafc; font-family: sans-serif; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
              .box { background: rgba(22, 27, 46, 0.8); border: 1px solid rgba(99, 102, 241, 0.3); border-radius: 12px; padding: 2rem; max-width: 500px; text-align: center; }
              h1 { color: #818cf8; margin-top: 0; }
              a { color: #38bdf8; text-decoration: none; }
            </style>
          </head>
          <body>
            <div class="box">
              <h1>Kindling</h1>
              <p>FastAPI backend is running. Frontend build in progress or not built yet.</p>
              <p><a href="/api/health">Check /api/health</a> | <a href="/docs">API Docs</a></p>
            </div>
          </body>
        </html>
        """
