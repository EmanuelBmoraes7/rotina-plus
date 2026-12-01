"""Plano: importar texto, gerar rotina, consultar e marcar como feito."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from ...config import Config
from ...infra import db
from ...services import planning
from ..deps import get_config
from ..schemas import DoneIn, GenerateIn, ImportIn

router = APIRouter(prefix="/api", tags=["plano"])


@router.post("/import")
def import_text(body: ImportIn, cfg: Config = Depends(get_config)):
    try:
        return planning.import_text(cfg, body.text, replace=body.replace, regenerate=body.generate)
    except planning.ImportRejected as e:
        raise HTTPException(422, {"message": "Nada foi alterado: corrija as linhas abaixo.", "errors": e.errors}) from e


@router.post("/plan/generate")
def generate(body: GenerateIn | None = None, cfg: Config = Depends(get_config)):
    end = date.fromisoformat(body.end) if body and body.end else None
    return planning.generate(cfg, end)


@router.get("/plan")
def get_plan(start: date, end: date):
    return db.plan_between(start.isoformat(), end.isoformat())


@router.patch("/plan/{item_id}")
def set_done(item_id: int, body: DoneIn):
    item = db.get_plan_item(item_id)
    if item is None:
        raise HTTPException(404, "bloco não encontrado")
    if item.kind != "tarefa":
        raise HTTPException(400, "só tarefas podem ser marcadas como feitas")
    db.set_done(item_id, body.done)
    return {"ok": True}


@router.get("/now")
def now(cfg: Config = Depends(get_config)):
    """Relógio do servidor: o app usa o fuso daqui (Palmas), não o do aparelho."""
    n = cfg.now()
    return {"now": n.isoformat(timespec="milliseconds"), "date": n.date().isoformat(), "tz": cfg.tz_name}
