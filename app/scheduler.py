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
import threading
import time
from datetime import datetime, timedelta

from .config import Config
from .core.alerts import due_alerts
from .core.models import PlanItem, Settings
from .infra import db
from .infra.notifier import Notifier

log = logging.getLogger(__name__)


class AlertCache:
    """Plano de ontem/hoje/amanhã em memória.

    `invalidate()` pode ser chamado por outra thread enquanto a recarga acontece; um contador de
    geração garante que essa invalidação não se perde (a recarga só "limpa" a geração que viu).
    """

    def __init__(self, refresh_minutes: int):
        self.refresh_minutes = refresh_minutes
        self._generation = 1
        self._loaded_generation = 0
        self._lock = threading.Lock()
        self.day = None
        self.loaded_at = 0.0
        self.items: list[PlanItem] = []
        self.settings = Settings()
        self.sent: set[str] = set()

    @property
    def dirty(self) -> bool:
        return self._loaded_generation != self._generation

    @dirty.setter
    def dirty(self, value: bool) -> None:  # usado pelos testes
        with self._lock:
            self._loaded_generation = 0 if value else self._generation

    def invalidate(self) -> None:
        with self._lock:
            self._generation += 1

    def ensure_fresh(self, now: datetime) -> None:
        stale = time.monotonic() - self.loaded_at > self.refresh_minutes * 60
        if not (self.dirty or stale or self.day != now.date()):
            return
        with self._lock:
            generation = self._generation
        d = now.date()
        items = db.plan_between((d - timedelta(days=1)).isoformat(), (d + timedelta(days=1)).isoformat())
        settings = db.get_settings()
        since = (d - timedelta(days=1)).isoformat()
        # mantém também os enviados que não chegaram a ser gravados no banco (chave começa pela data)
        sent = db.sent_keys() | {k for k in self.sent if k[:10] >= since}
        self.items, self.settings, self.sent = items, settings, sent
        self.day, self.loaded_at = d, time.monotonic()
        with self._lock:
            self._loaded_generation = generation


class AlertScheduler:
    def __init__(self, cfg: Config, notifier: Notifier):
        self.cfg = cfg
        self.notifier = notifier
        self.cache = AlertCache(cfg.cache_refresh_minutes)
        self._task: asyncio.Task | None = None

    def invalidate(self) -> None:
        self.cache.invalidate()

    async def tick(self, now: datetime | None = None) -> int:
        """Envia os avisos vencidos. Retorna quantos foram enviados.

        A chave entra no conjunto de enviados ANTES de gravar no banco: se o banco falhar
        (ex.: Postgres hibernando), o aviso não é repetido no próximo ciclo.
        Um aviso com erro não impede os outros.
        """
        now = now or self.cfg.now()
        await asyncio.to_thread(self.cache.ensure_fresh, now)
        sent = 0
        for alert in due_alerts(self.cache.items, self.cache.settings, now, self.cache.sent):
            try:
                delivered = await asyncio.to_thread(self.notifier.send, alert.message)
            except Exception:
                log.exception("Falha ao enviar aviso %s", alert.key)
                continue
            if not delivered:
                continue
            self.cache.sent.add(alert.key)
            sent += 1
            log.info("Aviso enviado: %s", alert.key)
            try:
                await asyncio.to_thread(db.mark_sent, alert.key)
            except Exception:
                log.exception("Aviso enviado mas não gravado no banco: %s", alert.key)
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
