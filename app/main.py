"""Ponto de entrada: monta o app a partir de um Config.

Produção:  uvicorn app.main:create_app --factory
Testes:    create_app(Config(...)) com o que o teste precisar
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from . import __version__
from .config import Config
from .infra import db
from .infra.notifier import build_notifier
from .scheduler import AlertScheduler
from .web import security
from .web.routes import auth, calendar, items, pages, plan, system

STATIC_DIR = Path(__file__).resolve().parent / "static"
ROUTERS = (pages.router, auth.router, items.router, plan.router, calendar.router, system.router)

log = logging.getLogger("rotina")


def create_app(config: Config | None = None) -> FastAPI:
    if config is None:
        load_dotenv()
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        config = Config.from_env()

    db.configure(config.database_url, config.db_path)
    notifier = build_notifier(config)
    scheduler = AlertScheduler(config, notifier)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.init()
        app.state.session_epoch = db.get_session_epoch()
        if config.scheduler_enabled:
            scheduler.start()
        log.info(
            "Rotina+ %s no ar — banco %s, fuso %s, WhatsApp %s, login %s",
            __version__,
            db.backend(),
            config.tz_name,
            type(notifier).__name__,
            f"ativo ({config.session_days} dias)" if config.auth_enabled else "DESATIVADO",
        )
        yield
        await scheduler.stop()

    app = FastAPI(
        title="Rotina+", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.config = config
    app.state.notifier = notifier
    app.state.scheduler = scheduler
    app.state.login_limiter = security.LoginLimiter()
    app.state.session_epoch = 0
    security.harden_logging()

    @app.middleware("http")
    async def refresh_scheduler_on_write(request: Request, call_next):
        response = await call_next(request)
        if request.method != "GET" and request.url.path.startswith("/api/") and response.status_code < 400:
            scheduler.invalidate()
        return response

    security.install(app, config)  # por fora do middleware acima: só requisições autorizadas chegam nele
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    for router in ROUTERS:
        app.include_router(router)
    return app
