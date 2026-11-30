import asyncio
import calendar
import logging
import os
import re
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import HTMLResponse, Response  # noqa: E402
from pydantic import BaseModel, Field, field_validator  # noqa: E402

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
HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
notifier = get_notifier()


def now() -> datetime:
    return datetime.now(TZ)


# ---------------- agendador de avisos ----------------
async def tick():
    n = now()
    items = db.plan_between((n.date() - timedelta(days=1)).isoformat(), (n.date() + timedelta(days=1)).isoformat())
    for a in due_alerts(items, db.get_settings(), n, db.sent_keys()):
        if await asyncio.to_thread(notifier.send, a.message):
            db.mark_sent(a.key)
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
    log.info("Rotina+ no ar — fuso %s, WhatsApp via %s", TZ, type(notifier).__name__)
    yield
    task.cancel()


app = FastAPI(title="Rotina+", lifespan=lifespan)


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
STATIC = Path(__file__).parent / "static"


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/icon.svg")
def icon():
    return Response((STATIC / "icon.svg").read_text(encoding="utf-8"), media_type="image/svg+xml")


@app.get("/manifest.webmanifest")
def manifest():
    return {"name": "Rotina+ · organize seu dia", "short_name": "Rotina+", "start_url": "/",
            "display": "standalone", "background_color": "#fbf7ff", "theme_color": "#b07cf7",
            "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]}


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
    out = {"events": len(res["events"]), "routines": len(res["routines"]),
           "tasks": len(res["tasks"]), "errors": res["errors"]}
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
    items, warnings = generate_plan(n, end, db.list_("events"), db.list_("routines"),
                                    db.list_("tasks"), db.get_settings(), db.done_minutes())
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
    items = db.plan_between((n.date() - timedelta(days=7)).isoformat(),
                            (n.date() + timedelta(days=120)).isoformat())
    body = build_ics(items, TZ, db.get_settings().minutes_before_end())
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="minha-rotina.ics"'})


@app.post("/api/gcal/push")
def gcal_push():
    try:
        svc = gcal.get_service()
    except Exception as e:
        raise HTTPException(400, str(e))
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
        raise HTTPException(400, str(e))
    n = now()
    existing = {e.notes for e in db.list_("events") if e.category == "google"}
    new = [e for e in gcal.pull_events(svc, TZ, n.date(), _end_of_month(n.date()) + timedelta(days=31))
           if e.notes not in existing]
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
    return {"ok": True, "provider": type(notifier).__name__, "tz": str(TZ), "settings": asdict(db.get_settings())}
