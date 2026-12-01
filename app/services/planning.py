"""Casos de uso do planejamento: importar texto e (re)gerar a rotina."""

from __future__ import annotations

import calendar
from datetime import date

from ..config import Config
from ..core.parser import parse_text
from ..core.planner import generate_plan
from ..infra import db


def end_of_month(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def generate(cfg: Config, end: date | None = None) -> dict:
    """Refaz o plano de agora em diante, mantendo o que já foi marcado como feito."""
    now = cfg.now()
    end = end or end_of_month(now.date())
    items, warnings = generate_plan(
        now,
        end,
        db.list_("events"),
        db.list_("routines"),
        db.list_("tasks"),
        db.get_settings(),
        db.done_minutes(),
    )
    db.replace_future_plan(now.date().isoformat(), now.strftime("%H:%M"), items)
    return {"created": len(items), "until": items[-1].date if items else end.isoformat(), "warnings": warnings}


def import_text(cfg: Config, text: str, replace: bool = False, regenerate: bool = True) -> dict:
    parsed = parse_text(text, cfg.now().date())
    if replace:
        db.clear_all()
    for table in ("events", "routines", "tasks"):
        for obj in parsed[table]:
            db.insert(table, obj)
    out = {k: len(parsed[k]) for k in ("events", "routines", "tasks")} | {"errors": parsed["errors"]}
    if regenerate:
        out["plan"] = generate(cfg)
    return out
