"""Configuração do app — o ÚNICO lugar que lê variáveis de ambiente.

Todo o resto recebe um `Config` pronto. Para ver o que dá para configurar, leia esta
classe ou o `.env.example`.
"""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    return default if raw is None or raw.strip() == "" else raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    # banco
    database_url: str = ""  # vazio = SQLite em db_path
    db_path: str = "data/rotina.db"
    # tempo
    tz_name: str = "America/Araguaina"
    # agendador de avisos
    scheduler_enabled: bool = True
    check_every_seconds: int = 30
    cache_refresh_minutes: int = 60
    # acesso
    app_password: str = ""  # vazio = sem login (só para uso local)
    secret_key: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    session_days: int = 365
    cookie_secure: bool = False
    # WhatsApp
    whatsapp_provider: str = "console"
    callmebot_phone: str = ""
    callmebot_apikey: str = ""
    twilio_sid: str = ""
    twilio_token: str = ""
    twilio_from: str = ""
    twilio_to: str = ""

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)

    @property
    def auth_enabled(self) -> bool:
        return bool(self.app_password)

    def now(self) -> datetime:
        return datetime.now(self.tz)

    @classmethod
    def from_env(cls) -> Config:
        secret = _env("SECRET_KEY")
        if not secret:
            secret = secrets.token_urlsafe(32)
            log.warning("SECRET_KEY não definida — usando uma temporária (o login cai a cada reinício).")
        on_render = bool(os.getenv("RENDER"))
        return cls(
            database_url=_env("DATABASE_URL"),
            db_path=_env("DB_PATH", "data/rotina.db"),
            tz_name=_env("TZ_NAME", "America/Araguaina"),
            scheduler_enabled=_bool("SCHEDULER_ENABLED", True),
            check_every_seconds=int(_env("CHECK_EVERY_SECONDS", "30")),
            cache_refresh_minutes=int(_env("CACHE_REFRESH_MINUTES", "60")),
            app_password=os.getenv("APP_PASSWORD", ""),
            secret_key=secret,
            session_days=int(_env("SESSION_DAYS", "365")),
            cookie_secure=_bool("COOKIE_SECURE", on_render),
            whatsapp_provider=_env("WHATSAPP_PROVIDER", "console").lower(),
            callmebot_phone=_env("CALLMEBOT_PHONE"),
            callmebot_apikey=_env("CALLMEBOT_APIKEY"),
            twilio_sid=_env("TWILIO_ACCOUNT_SID"),
            twilio_token=_env("TWILIO_AUTH_TOKEN"),
            twilio_from=_env("TWILIO_WHATSAPP_FROM"),
            twilio_to=_env("TWILIO_WHATSAPP_TO"),
        )
