"""Calendário: feed .ics (assinável por URL com token) e Google Agenda."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from ...config import Config
from ...infra.gcal import NotAuthorized
from ...services import calendar as calendar_service
from ..deps import get_config
from ..security import ics_token

router = APIRouter(tags=["calendário"])


@router.get("/calendar.ics")
def ics(cfg: Config = Depends(get_config)):
    return Response(
        calendar_service.ics_feed(cfg),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="minha-rotina.ics"'},
    )


@router.get("/api/ics-url")
def ics_url(request: Request, cfg: Config = Depends(get_config)):
    base = str(request.base_url).rstrip("/")
    if cfg.cookie_secure and base.startswith("http://"):
        base = "https://" + base.removeprefix("http://")
    return {"url": f"{base}/calendar.ics" + (f"?token={ics_token(cfg)}" if cfg.auth_enabled else "")}


@router.post("/api/gcal/push")
def gcal_push(cfg: Config = Depends(get_config)):
    try:
        return calendar_service.push_to_google(cfg)
    except NotAuthorized as e:
        raise HTTPException(400, str(e)) from e


@router.post("/api/gcal/pull")
def gcal_pull(cfg: Config = Depends(get_config)):
    try:
        return calendar_service.pull_from_google(cfg)
    except NotAuthorized as e:
        raise HTTPException(400, str(e)) from e
