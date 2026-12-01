"""Configurações do usuário, saúde do sistema, backup e teste do WhatsApp."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from ... import __version__
from ...config import Config
from ...core.models import Settings
from ...infra import db
from ...infra.notifier import Notifier
from ..deps import get_config, get_notifier
from ..schemas import SettingsIn

router = APIRouter(prefix="/api", tags=["sistema"])


@router.get("/settings")
def get_settings():
    return db.get_settings()


@router.put("/settings")
def put_settings(body: SettingsIn):
    db.save_settings(Settings(**body.model_dump()))
    return db.get_settings()


@router.get("/health")
def health(cfg: Config = Depends(get_config), notifier: Notifier = Depends(get_notifier)):
    return {
        "ok": True,
        "version": __version__,
        "db": db.backend(),
        "tz": cfg.tz_name,
        "whatsapp": type(notifier).__name__,
        "auth": cfg.auth_enabled,
        "session_days": cfg.session_days,
        "settings": asdict(db.get_settings()),
    }


@router.get("/export")
def export():
    return JSONResponse(
        db.export_all(), headers={"Content-Disposition": 'attachment; filename="rotina-plus-backup.json"'}
    )


@router.post("/test")
def test_whatsapp(notifier: Notifier = Depends(get_notifier)):
    if not notifier.send("🔔 Teste do Rotina+: o WhatsApp está funcionando!"):
        raise HTTPException(502, "Falha ao enviar — confira as variáveis do WhatsApp")
    return {"ok": True}
