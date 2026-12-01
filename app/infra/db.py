"""Persistência com SQLAlchemy Core.

- Local / testes: SQLite (padrão, arquivo em data/rotina.db)
- Produção: Postgres (Neon) via DATABASE_URL
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    and_,
    create_engine,
    or_,
    select,
)
from sqlalchemy import delete as sa_delete
from sqlalchemy import insert as sa_insert
from sqlalchemy import update as sa_update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from ..core.models import Event, PlanItem, Routine, Settings, Task
from ..core.timeutil import span

metadata = MetaData()

events = Table(
    "events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", String(200), nullable=False),
    Column("date", String(10), nullable=False, index=True),
    Column("start", String(5), nullable=False),
    Column("end", String(5), nullable=False),
    Column("category", String(30), nullable=False, default="evento"),
    Column("notes", Text, nullable=False, default=""),
)
routines = Table(
    "routines",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", String(200), nullable=False),
    Column("start", String(5), nullable=False),
    Column("end", String(5), nullable=False),
    Column("days", String(20), nullable=False),
    Column("active", Boolean, nullable=False, default=True),
)
tasks = Table(
    "tasks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", String(200), nullable=False),
    Column("total_minutes", Integer, nullable=False),
    Column("deadline", String(10), nullable=False),
    Column("priority", Integer, nullable=False, default=2),
    Column("min_block", Integer, nullable=False, default=30),
    Column("max_block", Integer, nullable=False, default=90),
    Column("max_per_day", Integer, nullable=False, default=120),
    Column("preferred", String(20), nullable=False, default="qualquer"),
    Column("start_date", String(10)),
)
plan_items = Table(
    "plan_items",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("date", String(10), nullable=False, index=True),
    Column("start", String(5), nullable=False),
    Column("end", String(5), nullable=False),
    Column("title", String(200), nullable=False),
    Column("kind", String(10), nullable=False),
    Column("ref_id", Integer),
    Column("done", Boolean, nullable=False, default=False),
)
kv = Table(
    "kv",
    metadata,
    Column("key", String(50), primary_key=True),
    Column("value", Text),
)
sent_alerts = Table(
    "sent_alerts",
    metadata,
    Column("key", String(400), primary_key=True),
    Column("sent_at", DateTime(timezone=True), nullable=False),
)

TABLES = {"events": events, "routines": routines, "tasks": tasks}
MODELS = {"events": Event, "routines": Routine, "tasks": Task}
ORDER = {"events": (events.c.date, events.c.start), "routines": (routines.c.start,), "tasks": (tasks.c.deadline,)}

_engine: Engine | None = None


def normalize_url(database_url: str, db_path: str) -> str:
    """Sem DATABASE_URL → SQLite em db_path. postgres:// e postgresql:// → driver psycopg 3."""
    url = (database_url or "").strip()
    if not url:
        return f"sqlite:///{db_path}"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def configure(database_url: str = "", db_path: str = "data/rotina.db") -> Engine:
    """Cria o engine. Chamado uma vez pelo create_app (e pelos testes)."""
    global _engine
    url = normalize_url(database_url, db_path)
    if _engine is not None:
        _engine.dispose()
    if url.startswith("sqlite"):
        path = url.removeprefix("sqlite:///")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        _engine = create_engine(url, connect_args={"check_same_thread": False})
    else:
        _engine = create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2, pool_recycle=300)
    return _engine


def engine() -> Engine:
    if _engine is None:
        raise RuntimeError("Banco não configurado: chame db.configure() antes.")
    return _engine


def backend() -> str:
    return engine().dialect.name


def init():
    metadata.create_all(engine())


def reset():
    """Apaga e recria todas as tabelas (usado nos testes)."""
    metadata.drop_all(engine())
    metadata.create_all(engine())


def _obj(model, row):
    d = dict(row._mapping)
    for f in fields(model):
        if f.type in ("bool", bool) and f.name in d and d[f.name] is not None:
            d[f.name] = bool(d[f.name])
    return model(**d)


def _values(model, obj) -> dict:
    d = asdict(obj)
    d.pop("id", None)
    return {k: v for k, v in d.items() if k in {f.name for f in fields(model)}}


# ---------- CRUD genérico (events, routines, tasks) ----------
def list_(table: str):
    t = TABLES[table]
    with engine().connect() as c:
        return [_obj(MODELS[table], r) for r in c.execute(select(t).order_by(*ORDER[table]))]


def get(table: str, oid: int):
    t = TABLES[table]
    with engine().connect() as c:
        row = c.execute(select(t).where(t.c.id == oid)).first()
    return _obj(MODELS[table], row) if row else None


def _insert(conn, table: str, obj):
    res = conn.execute(sa_insert(TABLES[table]).values(**_values(MODELS[table], obj)))
    obj.id = res.inserted_primary_key[0]
    return obj


def insert(table: str, obj):
    with engine().begin() as c:
        return _insert(c, table, obj)


def import_batch(objects: dict[str, list], replace: bool = False) -> None:
    """Grava eventos/rotinas/tarefas numa única transação: ou entra tudo, ou nada muda."""
    with engine().begin() as c:
        if replace:
            for t in (events, routines, tasks, plan_items):
                c.execute(sa_delete(t))
        for table in ("events", "routines", "tasks"):
            for obj in objects.get(table, []):
                _insert(c, table, obj)


def update(table: str, oid: int, obj):
    t = TABLES[table]
    with engine().begin() as c:
        c.execute(sa_update(t).where(t.c.id == oid).values(**_values(MODELS[table], obj)))
    obj.id = oid
    return obj


def delete(table: str, oid: int):
    t = TABLES[table]
    with engine().begin() as c:
        c.execute(sa_delete(t).where(t.c.id == oid))


# ---------- Chave-valor (configurações, época das sessões) ----------
def get_kv(key: str) -> str | None:
    with engine().connect() as c:
        return c.execute(select(kv.c.value).where(kv.c.key == key)).scalar()


def set_kv(key: str, value: str) -> None:
    with engine().begin() as c:
        c.execute(sa_delete(kv).where(kv.c.key == key))
        c.execute(sa_insert(kv).values(key=key, value=value))


def get_settings() -> Settings:
    raw = get_kv("settings")
    base = asdict(Settings())
    if raw:
        base.update({k: v for k, v in json.loads(raw).items() if k in base})
    return Settings(**base)


def save_settings(s: Settings) -> None:
    set_kv("settings", json.dumps(asdict(s)))


def get_session_epoch() -> int:
    raw = get_kv("session_epoch")
    return int(raw) if raw and raw.isdigit() else 0


def bump_session_epoch() -> int:
    epoch = get_session_epoch() + 1
    set_kv("session_epoch", str(epoch))
    return epoch


# ---------- Plano ----------
def plan_between(start: str, end: str) -> list[PlanItem]:
    q = select(plan_items).where(plan_items.c.date.between(start, end)).order_by(plan_items.c.date, plan_items.c.start)
    with engine().connect() as c:
        return [_obj(PlanItem, r) for r in c.execute(q)]


def all_plan() -> list[PlanItem]:
    with engine().connect() as c:
        return [
            _obj(PlanItem, r) for r in c.execute(select(plan_items).order_by(plan_items.c.date, plan_items.c.start))
        ]


def get_plan_item(pid: int) -> PlanItem | None:
    with engine().connect() as c:
        row = c.execute(select(plan_items).where(plan_items.c.id == pid)).first()
    return _obj(PlanItem, row) if row else None


def done_items_from(day: str) -> list[PlanItem]:
    """Blocos já marcados como feitos de `day` em diante (continuam ocupando o horário)."""
    q = select(plan_items).where(and_(plan_items.c.done.is_(True), plan_items.c.date >= day))
    with engine().connect() as c:
        return [_obj(PlanItem, r) for r in c.execute(q)]


def done_minutes() -> dict[int, int]:
    q = select(plan_items.c.ref_id, plan_items.c.start, plan_items.c.end).where(
        and_(plan_items.c.kind == "tarefa", plan_items.c.done.is_(True))
    )
    out: dict[int, int] = {}
    with engine().connect() as c:
        for ref, s, e in c.execute(q):
            out[ref] = out.get(ref, 0) + span(s, e)
    return out


def replace_future_plan(today: str, now_hm: str, items: list[PlanItem]):
    """Apaga o que ainda não aconteceu (e não foi marcado como feito) e grava o plano novo."""
    p = plan_items.c
    with engine().begin() as c:
        c.execute(
            sa_delete(plan_items).where(
                and_(p.done.is_(False), or_(p.date > today, and_(p.date == today, p.end > now_hm)))
            )
        )
        if items:
            c.execute(
                sa_insert(plan_items),
                [
                    {
                        "date": i.date,
                        "start": i.start,
                        "end": i.end,
                        "title": i.title,
                        "kind": i.kind,
                        "ref_id": i.ref_id,
                        "done": False,
                    }
                    for i in items
                ],
            )


def set_done(pid: int, done: bool):
    with engine().begin() as c:
        c.execute(sa_update(plan_items).where(plan_items.c.id == pid).values(done=bool(done)))


def clear_all():
    with engine().begin() as c:
        for t in (events, routines, tasks, plan_items):
            c.execute(sa_delete(t))


def export_all() -> dict:
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "settings": asdict(get_settings()),
        **{name: [asdict(o) for o in list_(name)] for name in TABLES},
        "plan": [asdict(i) for i in all_plan()],
    }


# ---------- Alertas enviados ----------
def sent_keys() -> set[str]:
    cutoff = datetime.now(UTC) - timedelta(days=3)
    with engine().begin() as c:
        c.execute(sa_delete(sent_alerts).where(sent_alerts.c.sent_at < cutoff))
        return {r[0] for r in c.execute(select(sent_alerts.c.key))}


def mark_sent(key: str):
    try:
        with engine().begin() as c:
            c.execute(sa_insert(sent_alerts).values(key=key, sent_at=datetime.now(UTC)))
    except IntegrityError:
        pass
