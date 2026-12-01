"""Autenticação e segurança HTTP.

Login uma vez por aparelho: a sessão fica num cookie assinado, vale `SESSION_DAYS` (padrão
365) e é renovada com o uso. A sessão carrega uma impressão digital da senha e da "época" das
sessões: trocar `APP_PASSWORD` ou usar "Sair de todos os aparelhos" (que avança a época)
invalida todos os cookies emitidos antes.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..config import Config

SESSION_KEY = "auth"
SESSION_TOUCHED = "t"
SESSION_COOKIE = "rotina_session"
SESSION_REFRESH_SECONDS = 24 * 3600  # renova o cookie no máximo 1x por dia
MAX_BODY_BYTES = 64 * 1024
PUBLIC_PATHS = {"/login", "/api/login", "/healthz", "/robots.txt", "/manifest.webmanifest"}
PUBLIC_PREFIXES = ("/static/",)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
        "manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


# ---------------- segredos derivados ----------------
def _hmac(cfg: Config, msg: str) -> str:
    return hmac.new(cfg.secret_key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def _same(a: str, b: str) -> bool:
    """Comparação em tempo constante que aceita qualquer texto (inclusive não-ASCII)."""
    return hmac.compare_digest(a.encode(), b.encode())


def session_fingerprint(cfg: Config, epoch: int) -> str:
    return _hmac(cfg, f"session:{epoch}:{cfg.app_password}")[:24]


def ics_token(cfg: Config) -> str:
    """Token do calendário. Muda quando a senha muda (trocar a senha revoga o link)."""
    return _hmac(cfg, "calendar.ics:" + cfg.app_password)[:32]


def check_password(cfg: Config, password: str) -> bool:
    return _same(password, cfg.app_password)


# ---------------- sessão ----------------
def _epoch(request: Request) -> int:
    return request.app.state.session_epoch


def is_authenticated(request: Request, cfg: Config) -> bool:
    if not cfg.auth_enabled:
        return True
    return _same(str(request.session.get(SESSION_KEY, "")), session_fingerprint(cfg, _epoch(request)))


def start_session(request: Request, cfg: Config) -> None:
    request.session.clear()
    request.session[SESSION_KEY] = session_fingerprint(cfg, _epoch(request))
    request.session[SESSION_TOUCHED] = int(time.time())


def touch_session(request: Request) -> None:
    """Sessão deslizante: se o último carimbo tem mais de 1 dia, regrava o cookie, o que reinicia
    a validade (Max-Age e a data da assinatura). Quem usa o app não é deslogado."""
    if time.time() - int(request.session.get(SESSION_TOUCHED, 0)) > SESSION_REFRESH_SECONDS:
        request.session[SESSION_TOUCHED] = int(time.time())


# ---------------- limite de tentativas ----------------
def client_ip(request) -> str:
    """IP do cliente atrás do proxy do Render. O proxy ACRESCENTA o IP real ao final do
    X-Forwarded-For; os itens anteriores vêm do cliente e podem ser forjados."""
    fwd = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if fwd:
        return fwd[-1]
    return request.client.host if request.client else "?"


class LoginLimiter:
    """Janela deslizante por IP **e** global. O limite global protege a senha única mesmo
    que alguém consiga variar o IP (ex.: muitas máquinas)."""

    GLOBAL_KEY = "*"

    def __init__(self, max_attempts: int = 8, global_max: int = 30, window_seconds: int = 600, max_ips: int = 10_000):
        self.max_attempts, self.global_max, self.window, self.max_ips = (
            max_attempts,
            global_max,
            window_seconds,
            max_ips,
        )
        self._hits: dict[str, deque] = defaultdict(deque)

    def _prune(self, key: str) -> deque:
        q, now = self._hits[key], time.monotonic()
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, ip: str) -> bool:
        return len(self._prune(self.GLOBAL_KEY)) >= self.global_max or len(self._prune(ip)) >= self.max_attempts

    def failure(self, ip: str) -> None:
        if len(self._hits) > self.max_ips:  # não deixa a memória crescer sem limite
            for key in [k for k, q in self._hits.items() if k != self.GLOBAL_KEY and not self._prune(k)]:
                del self._hits[key]
        now = time.monotonic()
        self._prune(ip).append(now)
        self._prune(self.GLOBAL_KEY).append(now)

    def success(self, ip: str) -> None:
        self._hits.pop(ip, None)

    def clear(self) -> None:
        self._hits.clear()


# ---------------- logs ----------------
class RedactQueryString(logging.Filter):
    """Tira a query string das linhas do access log (ela pode conter o token do calendário)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (*args[:2], args[2].split("?", 1)[0] + "?…", *args[3:])
        return True


def harden_logging() -> None:
    """httpx registra a URL completa (com a apikey do CallMeBot) em INFO: só avisos e erros."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactQueryString) for f in access.filters):
        access.addFilter(RedactQueryString())


# ---------------- limites de requisição (ASGI puro, vale também para corpo em chunks) ----------------
class RequestLimits:
    """Recusa corpos acima de MAX_BODY_BYTES (413) e descarta o header Range (o app não serve
    arquivos grandes; o header só seria vetor de abuso).

    Com Content-Length, decide na hora. Sem ele (envio em partes), lê o corpo até o limite antes
    de repassar — no máximo 64 KB em memória."""

    def __init__(self, app: ASGIApp, max_body: int = MAX_BODY_BYTES):
        self.app, self.max_body = app, max_body

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = [(k, v) for k, v in scope["headers"] if k != b"range"]
        scope = {**scope, "headers": headers}
        declared = next((v for k, v in headers if k == b"content-length"), None)
        if declared is not None:
            if not declared.isdigit() or int(declared) > self.max_body:
                return await _too_large(scope, receive, send)
            return await self.app(scope, receive, send)
        if scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)

        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > self.max_body:
                return await _too_large(scope, receive, send)

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


async def _too_large(scope: Scope, receive: Receive, send: Send) -> None:
    await JSONResponse({"detail": "requisição grande demais"}, status_code=413)(scope, receive, send)


# ---------------- instalação ----------------
def _is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def install(app: FastAPI, cfg: Config) -> None:
    """Registra, de dentro para fora: guard (autenticação + headers) → sessão → limites."""

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        authed = is_authenticated(request, cfg)
        if authed and cfg.auth_enabled:
            touch_session(request)
        allowed = (
            authed
            or _is_public(path)
            or (path == "/calendar.ics" and _same(request.query_params.get("token", ""), ics_token(cfg)))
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

    app.add_middleware(
        SessionMiddleware,
        secret_key=cfg.secret_key,
        session_cookie=SESSION_COOKIE,
        max_age=cfg.session_days * 24 * 3600,
        same_site="lax",
        https_only=cfg.cookie_secure,
    )
    app.add_middleware(RequestLimits)
