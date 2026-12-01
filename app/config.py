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
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 12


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
    # Google Agenda (opcional)
    google_credentials: str = "credentials.json"
    google_token_path: str = "data/google_token.json"  # noqa: S105 (caminho de arquivo, não senha)
    google_token_json: str = ""

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.tz_name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"TZ_NAME inválido: {self.tz_name!r}") from None
        if not 5 <= self.check_every_seconds <= 120:
            raise ValueError("CHECK_EVERY_SECONDS deve ficar entre 5 e 120 (a tolerância dos avisos é 3 min)")
        if not 1 <= self.cache_refresh_minutes <= 24 * 60:
            raise ValueError("CACHE_REFRESH_MINUTES deve ficar entre 1 e 1440")
        if not 1 <= self.session_days <= 3650:
            raise ValueError("SESSION_DAYS deve ficar entre 1 e 3650")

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
        password = os.getenv("APP_PASSWORD", "")
        if on_render and len(password.strip()) < MIN_PASSWORD_LENGTH:
            raise RuntimeError(
                f"APP_PASSWORD é obrigatória em produção e precisa ter pelo menos {MIN_PASSWORD_LENGTH} caracteres."
            )
        return cls(
            database_url=_env("DATABASE_URL"),
            db_path=_env("DB_PATH", "data/rotina.db"),
            tz_name=_env("TZ_NAME", "America/Araguaina"),
            scheduler_enabled=_bool("SCHEDULER_ENABLED", True),
            check_every_seconds=int(_env("CHECK_EVERY_SECONDS", "30")),
            cache_refresh_minutes=int(_env("CACHE_REFRESH_MINUTES", "60")),
            app_password=password,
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
            google_credentials=_env("GOOGLE_CREDENTIALS", "credentials.json"),
            google_token_path=_env("GOOGLE_TOKEN", "data/google_token.json"),
            google_token_json=os.getenv("GOOGLE_TOKEN_JSON", ""),
        )
