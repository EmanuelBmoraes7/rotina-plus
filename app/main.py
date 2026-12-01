import asyncio
import calendar
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402
from starlette.middleware.sessions import SessionMiddleware  # noqa: E402

from . import db, gcal  # noqa: E402
from .alerts import due_alerts  # noqa: E402
from .ics import build_ics  # noqa: E402
from .models import Event, Routine, Settings, Task  # noqa: E402
from .notifier import get_notifier  # noqa: E402
from .parser import parse_text  # noqa: E402
from .planner import generate_plan  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rotina")

TZ = ZoneInfo(os.getenv("TZ_NAME", "America/Araguaina"))  # Palmas-TO (UTC-3)
CHECK_EVERY = int(os.getenv("CHECK_EVERY_SECONDS", "30"))
CACHE_REFRESH_MIN = int(os.getenv("CACHE_REFRESH_MINUTES", "60"))
HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
notifier = get_notifier()
STATIC = Path(__file__).parent / "static"

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    SECRET_KEY = secrets.token_urlsafe(32)
    log.warning("SECRET_KEY não definido — usando chave temporária (sessões caem a cada reinício)")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "1" if os.getenv("RENDER") else "0") == "1"


def app_password() -> str:
    return os.getenv("APP_PASSWORD", "")


def ics_token() -> str:
    return hmac.new(SECRET_KEY.encode(), b"calendar.ics", hashlib.sha256).hexdigest()[:32]


def now() -> datetime:
    return datetime.now(TZ)


# ---------------- agendador de avisos ----------------
class AlertCache:
    """Mantém em memória o plano de ontem/hoje/amanhã. O agendador consulta o cache a cada
    ciclo e só vai ao banco quando algo muda, o dia vira ou a cada CACHE_REFRESH_MINUTES —
    assim o Postgres serverless (Neon) pode hibernar e o plano gratuito rende o mês todo."""

    def __init__(self):
        self.dirty = True
        self.day = None
        self.loaded_at = 0.0
        self.items = []
        self.settings = Settings()
        self.sent: set[str] = set()

    def invalidate(self):
        self.dirty = True

    def ensure_fresh(self, n: datetime):
        stale = time.monotonic() - self.loaded_at > CACHE_REFRESH_MIN * 60
        if self.dirty or stale or self.day != n.date():
            d = n.date()
            self.items = db.plan_between((d - timedelta(days=1)).isoformat(), (d + timedelta(days=1)).isoformat())
            self.settings = db.get_settings()
            self.sent = db.sent_keys()
            self.day, self.loaded_at, self.dirty = d, time.monotonic(), False


cache = AlertCache()


async def tick():
    n = now()
    await asyncio.to_thread(cache.ensure_fresh, n)
    for a in due_alerts(cache.items, cache.settings, n, cache.sent):
        if await asyncio.to_thread(notifier.send, a.message):
            await asyncio.to_thread(db.mark_sent, a.key)
            cache.sent.add(a.key)
            log.info("Aviso enviado: %s", a.key)


async def loop():
    while True:
        try:
            await tick()
        except Exception:
            log.exception("Erro no ciclo de avisos")
        await asyncio.sleep(CHECK_EVERY)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    task = asyncio.create_task(loop())
    log.info(
        "Rotina+ no ar — banco %s, fuso %s, WhatsApp via %s, login %s",
        db.backend(),
        TZ,
        type(notifier).__name__,
        "ativo" if app_password() else "DESATIVADO",
    )
    yield
    task.cancel()


app = FastAPI(title="Rotina+", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

PUBLIC_PATHS = {"/login", "/api/login", "/healthz", "/robots.txt", "/icon.svg", "/manifest.webmanifest"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    allowed = (
        not app_password()
        or path in PUBLIC_PATHS
        or request.session.get("auth") is True
        or (path == "/calendar.ics" and hmac.compare_digest(request.query_params.get("token", ""), ics_token()))
    )
    if not allowed:
        if path.startswith("/api/"):
            resp = JSONResponse({"detail": "não autenticado"}, status_code=401)
        else:
            resp = RedirectResponse("/login", status_code=303)
    else:
        resp = await call_next(request)
        if request.method != "GET" and path.startswith("/api/"):
            cache.invalidate()
    for k, v in SECURITY_HEADERS.items():
        resp.headers.setdefault(k, v)
    if COOKIE_SECURE:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return resp


# SessionMiddleware precisa envolver o guard (middlewares adicionados depois ficam por fora)
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie="rotina_session",
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
    https_only=COOKIE_SECURE,
)


# ---------------- login ----------------
_attempts: dict[str, deque] = defaultdict(deque)
MAX_ATTEMPTS, WINDOW_S = 8, 600


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "?")


class LoginIn(BaseModel):
    password: str


@app.get("/login", response_class=HTMLResponse)
def login_page():
    return (STATIC / "login.html").read_text(encoding="utf-8")


@app.post("/api/login")
def login(body: LoginIn, request: Request):
    ip, t = _client_ip(request), time.monotonic()
    q = _attempts[ip]
    while q and t - q[0] > WINDOW_S:
        q.popleft()
    if len(q) >= MAX_ATTEMPTS:
        raise HTTPException(429, "Muitas tentativas. Espere alguns minutos.")
    if not app_password() or hmac.compare_digest(body.password.encode(), app_password().encode()):
        request.session.clear()
        request.session["auth"] = True
        q.clear()
        return {"ok": True}
    q.append(t)
    raise HTTPException(401, "Senha incorreta")


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/healthz")
def healthz():
    """Usado pelo Render e pelo UptimeRobot. Não toca no banco (deixa o Neon hibernar)."""
    return {"status": "ok"}


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nDisallow: /\n"


# ---------------- schemas ----------------
def _hm(v):
    if not HM.match(v or ""):
        raise ValueError("use HH:MM")
    return v


def _iso(v):
    if v in (None, ""):
        return None
    date.fromisoformat(v)
    return v


class EventIn(BaseModel):
    title: str
    date: str
    start: str
    end: str
    category: str = "evento"
    notes: str = ""

    @field_validator("start", "end")
    @classmethod
    def v_hm(cls, v):
        return _hm(v)

    @field_validator("date")
    @classmethod
    def v_date(cls, v):
        if not _iso(v):
            raise ValueError("data obrigatória")
        return v


class RoutineIn(BaseModel):
    title: str
    start: str
    end: str
    days: str = "0,1,2,3,4"
    active: bool = True

    @field_validator("start", "end")
    @classmethod
    def v_hm(cls, v):
        return _hm(v)


class TaskIn(BaseModel):
    title: str
    total_minutes: int = Field(gt=0)
    deadline: str
    priority: int = Field(2, ge=1, le=3)
    min_block: int = Field(30, gt=0)
    max_block: int = Field(90, gt=0)
    max_per_day: int = Field(120, gt=0)
    preferred: str = "qualquer"
    start_date: str | None = None

    @field_validator("deadline", "start_date")
    @classmethod
    def v_date(cls, v):
        return _iso(v)


class SettingsIn(BaseModel):
    day_start: str = "07:00"
    day_end: str = "22:00"
    buffer_min: int = Field(10, ge=0)
    max_focus_per_day: int = Field(240, ge=0)
    lunch_start: str = ""
    lunch_end: str = ""
    alerts_before_end: str = "20,5"
    notify_start: bool = True
    notify_end: bool = True
    gcal_reminder_min: int = Field(10, ge=0)
    spread: bool = True
    user_name: str = ""


class ImportIn(BaseModel):
    text: str
    replace: bool = False
    generate: bool = True


class GenerateIn(BaseModel):
    end: str | None = None


class DoneIn(BaseModel):
    done: bool


SCHEMAS = {"events": (EventIn, Event), "routines": (RoutineIn, Routine), "tasks": (TaskIn, Task)}


# ---------------- páginas ----------------


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/icon.svg")
def icon():
    return Response((STATIC / "icon.svg").read_text(encoding="utf-8"), media_type="image/svg+xml")


@app.get("/manifest.webmanifest")
def manifest():
    return {
        "name": "Rotina+ · organize seu dia",
        "short_name": "Rotina+",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#fbf7ff",
        "theme_color": "#b07cf7",
        "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}],
    }


# ---------------- CRUD ----------------
for _table, (_In, _Model) in SCHEMAS.items():

    def _make(table=_table, In=_In, Model=_Model):
        @app.get(f"/api/{table}", name=f"list_{table}")
        def _list():
            return db.list_(table)

        @app.post(f"/api/{table}", status_code=201, name=f"create_{table}")
        def _create(body: In):  # type: ignore[valid-type]
            return db.insert(table, Model(**body.model_dump()))

        @app.put(f"/api/{table}/{{oid}}", name=f"update_{table}")
        def _update(oid: int, body: In):  # type: ignore[valid-type]
            return db.update(table, oid, Model(**body.model_dump()))

        @app.delete(f"/api/{table}/{{oid}}", status_code=204, name=f"delete_{table}")
        def _delete(oid: int):
            db.delete(table, oid)

    _make()


@app.get("/api/settings")
def get_settings():
    return db.get_settings()


@app.put("/api/settings")
def put_settings(s: SettingsIn):
    for k in ("day_start", "day_end"):
        _hm(getattr(s, k))
    db.save_settings(Settings(**s.model_dump()))
    return db.get_settings()


# ---------------- importação em texto ----------------
@app.post("/api/import")
def import_text(body: ImportIn):
    res = parse_text(body.text, now().date())
    if body.replace:
        db.clear_all()
    for e in res["events"]:
        db.insert("events", e)
    for r in res["routines"]:
        db.insert("routines", r)
    for t in res["tasks"]:
        db.insert("tasks", t)
    out = {
        "events": len(res["events"]),
        "routines": len(res["routines"]),
        "tasks": len(res["tasks"]),
        "errors": res["errors"],
    }
    if body.generate:
        out["plan"] = generate(GenerateIn())
    return out


# ---------------- plano ----------------
def _end_of_month(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


@app.post("/api/plan/generate")
def generate(body: GenerateIn | None = None):
    n = now()
    end = date.fromisoformat(body.end) if body and body.end else _end_of_month(n.date())
    items, warnings = generate_plan(
        n, end, db.list_("events"), db.list_("routines"), db.list_("tasks"), db.get_settings(), db.done_minutes()
    )
    db.replace_future_plan(n.date().isoformat(), n.strftime("%H:%M"), items)
    last = items[-1].date if items else end.isoformat()
    return {"created": len(items), "until": last, "warnings": warnings}


@app.get("/api/plan")
def get_plan(start: str, end: str):
    return db.plan_between(start, end)


@app.patch("/api/plan/{pid}")
def mark_done(pid: int, body: DoneIn):
    db.set_done(pid, body.done)
    return {"ok": True}


@app.get("/api/now")
def get_now():
    n = now()
    return {"now": n.isoformat(), "today": db.plan_between(n.date().isoformat(), n.date().isoformat())}


# ---------------- calendário ----------------
@app.get("/calendar.ics")
def ics():
    n = now()
    items = db.plan_between((n.date() - timedelta(days=7)).isoformat(), (n.date() + timedelta(days=120)).isoformat())
    body = build_ics(items, TZ, db.get_settings().minutes_before_end())
    return Response(
        body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="minha-rotina.ics"'},
    )


@app.post("/api/gcal/push")
def gcal_push():
    try:
        svc = gcal.get_service()
    except Exception as e:
        raise HTTPException(400, str(e)) from e
    n = now()
    items = [i for i in db.plan_between(n.date().isoformat(), (n.date() + timedelta(days=120)).isoformat())]
    google_ids = {e.id for e in db.list_("events") if e.category == "google"}
    items = [i for i in items if not (i.kind == "evento" and i.ref_id in google_ids)]  # evita duplicar
    end = date.fromisoformat(items[-1].date) if items else n.date()
    return gcal.push_plan(svc, items, TZ, n.date(), end, db.get_settings().gcal_reminder_min)


@app.post("/api/gcal/pull")
def gcal_pull():
    try:
        svc = gcal.get_service()
    except Exception as e:
        raise HTTPException(400, str(e)) from e
    n = now()
    existing = {e.notes for e in db.list_("events") if e.category == "google"}
    new = [
        e
        for e in gcal.pull_events(svc, TZ, n.date(), _end_of_month(n.date()) + timedelta(days=31))
        if e.notes not in existing
    ]
    for e in new:
        db.insert("events", e)
    return {"imported": len(new)}


@app.post("/api/test")
def test_message():
    if not notifier.send("🔔 Teste do Rotina+: o WhatsApp está funcionando!"):
        raise HTTPException(502, "Falha ao enviar — confira as variáveis no .env")
    return {"ok": True}


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "provider": type(notifier).__name__,
        "tz": str(TZ),
        "db": db.backend(),
        "auth": bool(app_password()),
        "settings": asdict(db.get_settings()),
    }


@app.get("/api/ics-url")
def ics_url(request: Request):
    base = str(request.base_url).rstrip("/")
    if COOKIE_SECURE and base.startswith("http://"):
        base = "https://" + base[len("http://") :]
    return {"url": f"{base}/calendar.ics" + (f"?token={ics_token()}" if app_password() else "")}


@app.get("/api/export")
def export():
    return JSONResponse(
        db.export_all(), headers={"Content-Disposition": 'attachment; filename="rotina-plus-backup.json"'}
    )
