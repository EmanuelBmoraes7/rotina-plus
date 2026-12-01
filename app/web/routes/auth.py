"""Login (uma vez por aparelho) e logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from ...config import Config
from ...infra import db
from ..deps import get_config, get_limiter
from ..schemas import LoginIn
from ..security import LoginLimiter, check_password, client_ip, is_authenticated, start_session

router = APIRouter(prefix="/api", tags=["acesso"])


@router.post("/login")
def login(
    body: LoginIn, request: Request, cfg: Config = Depends(get_config), limiter: LoginLimiter = Depends(get_limiter)
):
    ip = client_ip(request)
    if limiter.blocked(ip):
        raise HTTPException(429, "Muitas tentativas. Espere alguns minutos.")
    if cfg.auth_enabled and not check_password(cfg, body.password):
        limiter.failure(ip)
        raise HTTPException(401, "Senha incorreta")
    limiter.success(ip)
    start_session(request, cfg)
    return {"ok": True, "session_days": cfg.session_days}


@router.post("/logout-all")
def logout_all(request: Request):
    """Sai de todos os aparelhos: invalida todas as sessões emitidas até agora."""
    request.app.state.session_epoch = db.bump_session_epoch()
    request.session.clear()
    return {"ok": True}


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/session")
def session(request: Request, cfg: Config = Depends(get_config)):
    return {"authenticated": is_authenticated(request, cfg), "auth_enabled": cfg.auth_enabled}
