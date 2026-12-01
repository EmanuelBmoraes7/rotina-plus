"""Autenticação e segurança HTTP.

Login uma vez por aparelho: a sessão fica num cookie assinado com validade de
`SESSION_DAYS` (padrão 365) e é renovada a cada uso — quem abre o app pelo menos uma vez
por ano nunca mais digita a senha. Trocar `APP_PASSWORD` invalida todas as sessões
(a sessão guarda uma impressão digital da senha), o que serve de "sair de todos os aparelhos".
"""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from ..config import Config

SESSION_KEY = "auth"
SESSION_TOUCHED = "t"
SESSION_COOKIE = "rotina_session"
SESSION_REFRESH_SECONDS = 24 * 3600  # renova o cookie no máximo 1x por dia
PUBLIC_PATHS = {"/login", "/api/login", "/healthz", "/robots.txt", "/manifest.webmanifest"}
PUBLIC_PREFIXES = ("/static/",)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
        "manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


def _hmac(cfg: Config, msg: str) -> str:
    return hmac.new(cfg.secret_key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def password_fingerprint(cfg: Config) -> str:
    return _hmac(cfg, "password:" + cfg.app_password)[:24]


def ics_token(cfg: Config) -> str:
    return _hmac(cfg, "calendar.ics")[:32]


def check_password(cfg: Config, password: str) -> bool:
    return hmac.compare_digest(password.encode(), cfg.app_password.encode())


def is_authenticated(request: Request, cfg: Config) -> bool:
    if not cfg.auth_enabled:
        return True
    return hmac.compare_digest(str(request.session.get(SESSION_KEY, "")), password_fingerprint(cfg))


def start_session(request: Request, cfg: Config) -> None:
    request.session.clear()
    request.session[SESSION_KEY] = password_fingerprint(cfg)
    request.session[SESSION_TOUCHED] = int(time.time())


def touch_session(request: Request) -> None:
    """Sessão deslizante: se o último carimbo tem mais de 1 dia, regrava o cookie.
    Isso reinicia a validade (Max-Age e a assinatura com data) — quem usa o app não é deslogado."""
    if time.time() - int(request.session.get(SESSION_TOUCHED, 0)) > SESSION_REFRESH_SECONDS:
        request.session[SESSION_TOUCHED] = int(time.time())


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


class LoginLimiter:
    """Limita tentativas de login por IP numa janela deslizante."""

    def __init__(self, max_attempts: int = 8, window_seconds: int = 600):
        self.max_attempts, self.window = max_attempts, window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)

    def _prune(self, ip: str) -> deque:
        q, now = self._hits[ip], time.monotonic()
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, ip: str) -> bool:
        return len(self._prune(ip)) >= self.max_attempts

    def failure(self, ip: str) -> None:
        self._prune(ip).append(time.monotonic())

    def success(self, ip: str) -> None:
        self._hits.pop(ip, None)

    def clear(self) -> None:
        self._hits.clear()


def _is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def install(app: FastAPI, cfg: Config) -> None:
    """Registra o guard de autenticação + headers e a sessão (que precisa ficar por fora)."""

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        authed = is_authenticated(request, cfg)
        if authed and cfg.auth_enabled:
            touch_session(request)
        allowed = (
            authed
            or _is_public(path)
            or (path == "/calendar.ics" and hmac.compare_digest(request.query_params.get("token", ""), ics_token(cfg)))
        )
        if allowed:
            response = await call_next(request)
        elif path.startswith("/api/"):
            response = JSONResponse({"detail": "não autenticado"}, status_code=401)
        else:
            response = RedirectResponse("/login", status_code=303)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if cfg.cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    # adicionado por último = middleware mais externo → request.session existe dentro do guard
    app.add_middleware(
        SessionMiddleware,
        secret_key=cfg.secret_key,
        session_cookie=SESSION_COOKIE,
        max_age=cfg.session_days * 24 * 3600,
        same_site="lax",
        https_only=cfg.cookie_secure,
    )
