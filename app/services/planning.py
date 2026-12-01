"""Casos de uso do planejamento: importar texto e (re)gerar a rotina."""

from __future__ import annotations

from datetime import date, timedelta

from ..config import Config
from ..core.parser import parse_text
from ..core.planner import MAX_HORIZON_DAYS, generate_plan
from ..core.timeutil import end_of_month
from ..infra import db


class ImportRejected(ValueError):
    """Importação recusada sem alterar nada (ex.: 'começar do zero' com linhas inválidas)."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def generate(cfg: Config, end: date | None = None) -> dict:
    """Refaz o plano de agora em diante. Blocos já feitos são mantidos e continuam ocupando o horário."""
    now = cfg.now()
    today = now.date()
    end = min(end or end_of_month(today), today + timedelta(days=MAX_HORIZON_DAYS))
    items, warnings = generate_plan(
        now,
        end,
        db.list_("events"),
        db.list_("routines"),
        db.list_("tasks"),
        db.get_settings(),
        db.done_minutes(),
        kept=db.done_items_from(today.isoformat()),
    )
    db.replace_future_plan(today.isoformat(), now.strftime("%H:%M"), items)
    return {"created": len(items), "until": items[-1].date if items else end.isoformat(), "warnings": warnings}


def import_text(cfg: Config, text: str, replace: bool = False, regenerate: bool = True) -> dict:
    """Importa o texto numa transação só.

    Com `replace=True` (começar do zero), qualquer linha inválida cancela tudo — nada é apagado.
    Sem `replace`, as linhas válidas entram e as inválidas voltam na lista de erros.
    """
    parsed = parse_text(text, cfg.now().date())
    if replace and parsed["errors"]:
        raise ImportRejected(parsed["errors"])
    db.import_batch({k: parsed[k] for k in ("events", "routines", "tasks")}, replace=replace)
    out = {k: len(parsed[k]) for k in ("events", "routines", "tasks")} | {"errors": parsed["errors"]}
    if regenerate:
        out["plan"] = generate(cfg)
    return out
