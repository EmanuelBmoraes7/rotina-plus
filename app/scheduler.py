"""Agendador de avisos do WhatsApp.

Roda em segundo plano dentro do processo web. A cada `check_every_seconds` vê quais avisos
venceram (início, "faltam X min", fim) e envia. O plano de ontem/hoje/amanhã fica em cache
na memória: o banco só é consultado quando algo muda, o dia vira ou a cada
`cache_refresh_minutes` — assim o Postgres serverless pode hibernar.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import datetime, timedelta

from .config import Config
from .core.alerts import due_alerts
from .core.models import PlanItem, Settings
from .infra import db
from .infra.notifier import Notifier

log = logging.getLogger(__name__)


class AlertCache:
    def __init__(self, refresh_minutes: int):
        self.refresh_minutes = refresh_minutes
        self.dirty = True
        self.day = None
        self.loaded_at = 0.0
        self.items: list[PlanItem] = []
        self.settings = Settings()
        self.sent: set[str] = set()

    def invalidate(self) -> None:
        self.dirty = True

    def ensure_fresh(self, now: datetime) -> None:
        stale = time.monotonic() - self.loaded_at > self.refresh_minutes * 60
        if not (self.dirty or stale or self.day != now.date()):
            return
        d = now.date()
        self.items = db.plan_between((d - timedelta(days=1)).isoformat(), (d + timedelta(days=1)).isoformat())
        self.settings = db.get_settings()
        self.sent = db.sent_keys()
        self.day, self.loaded_at, self.dirty = d, time.monotonic(), False


class AlertScheduler:
    def __init__(self, cfg: Config, notifier: Notifier):
        self.cfg = cfg
        self.notifier = notifier
        self.cache = AlertCache(cfg.cache_refresh_minutes)
        self._task: asyncio.Task | None = None

    def invalidate(self) -> None:
        self.cache.invalidate()

    async def tick(self, now: datetime | None = None) -> int:
        """Envia os avisos vencidos. Retorna quantos foram enviados."""
        now = now or self.cfg.now()
        await asyncio.to_thread(self.cache.ensure_fresh, now)
        sent = 0
        for alert in due_alerts(self.cache.items, self.cache.settings, now, self.cache.sent):
            if await asyncio.to_thread(self.notifier.send, alert.message):
                await asyncio.to_thread(db.mark_sent, alert.key)
                self.cache.sent.add(alert.key)
                sent += 1
                log.info("Aviso enviado: %s", alert.key)
        return sent

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("Erro no ciclo de avisos")
            await asyncio.sleep(self.cfg.check_every_seconds)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
