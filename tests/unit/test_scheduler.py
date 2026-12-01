"""Agendador: envia cada aviso uma vez, no horário certo, e usa o cache."""

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.models import PlanItem
from app.infra import db
from app.scheduler import AlertScheduler

TZ = ZoneInfo("America/Araguaina")


class SpyNotifier:
    def __init__(self):
        self.messages: list[str] = []

    def send(self, text: str) -> bool:
        self.messages.append(text)
        return True


def test_envia_faltam_20_min_uma_vez(make_config):
    cfg = make_config()
    db.configure(cfg.database_url, cfg.db_path)
    db.reset()
    db.replace_future_plan("2026-11-30", "00:00", [PlanItem("2026-12-01", "14:00", "15:00", "Estudar", "tarefa", 1)])
    spy = SpyNotifier()
    scheduler = AlertScheduler(cfg, spy)

    at = datetime(2026, 12, 1, 14, 41, tzinfo=TZ)
    assert asyncio.run(scheduler.tick(at)) == 1
    assert "Faltam 20 min" in spy.messages[0]
    assert asyncio.run(scheduler.tick(at)) == 0  # não repete
    assert "2026-12-01|14:00|15:00|Estudar|before:20" in db.sent_keys()  # persistido


def test_cache_evita_ir_ao_banco_sem_mudancas(make_config, monkeypatch):
    cfg = make_config()
    db.configure(cfg.database_url, cfg.db_path)
    db.reset()
    scheduler = AlertScheduler(cfg, SpyNotifier())
    at = datetime(2026, 12, 1, 9, 0, tzinfo=TZ)
    asyncio.run(scheduler.tick(at))

    calls = []
    monkeypatch.setattr(db, "plan_between", lambda *a: calls.append(a) or [])
    asyncio.run(scheduler.tick(at))
    assert calls == []  # usou o cache
    scheduler.invalidate()
    asyncio.run(scheduler.tick(at))
    assert len(calls) == 1  # recarregou depois de uma mudança
