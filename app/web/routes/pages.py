"""Páginas HTML e rotas públicas (healthcheck, manifest, robots)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse

from ...config import Config
from ..deps import get_config
from ..security import is_authenticated

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
router = APIRouter(tags=["páginas"])


@router.get("/", include_in_schema=False)
def index():
    return FileResponse(TEMPLATES / "index.html", headers={"Cache-Control": "no-cache"})


@router.get("/login", include_in_schema=False)
def login_page(request: Request, cfg: Config = Depends(get_config)):
    if cfg.auth_enabled and is_authenticated(request, cfg):
        return RedirectResponse("/", status_code=303)  # já logada: vai direto pro app
    return FileResponse(TEMPLATES / "login.html", headers={"Cache-Control": "no-cache"})


@router.get("/healthz")
def healthz():
    """Usado pelo Render e pelo UptimeRobot. Não toca no banco (deixa o Postgres hibernar)."""
    return {"status": "ok"}


@router.get("/robots.txt", response_class=PlainTextResponse, include_in_schema=False)
def robots():
    return "User-agent: *\nDisallow: /\n"


@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return {
        "name": "Rotina+ · organize seu dia",
        "short_name": "Rotina+",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#fbf7ff",
        "theme_color": "#b07cf7",
        "icons": [
            {"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
            {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/apple-touch-icon.png", "sizes": "180x180", "type": "image/png", "purpose": "any"},
        ],
    }
