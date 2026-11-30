import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, fields

from .models import Event, PlanItem, Routine, Settings, Task

MODELS = {"events": Event, "routines": Routine, "tasks": Task}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  date TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, category TEXT DEFAULT 'evento', notes TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS routines (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  start TEXT NOT NULL, end TEXT NOT NULL, days TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  total_minutes INTEGER NOT NULL, deadline TEXT NOT NULL, priority INTEGER DEFAULT 2,
  min_block INTEGER DEFAULT 30, max_block INTEGER DEFAULT 90, max_per_day INTEGER DEFAULT 120,
  preferred TEXT DEFAULT 'qualquer', start_date TEXT);
CREATE TABLE IF NOT EXISTS plan_items (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
  start TEXT NOT NULL, end TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL,
  ref_id INTEGER, done INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_plan_date ON plan_items(date);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sent_alerts (key TEXT PRIMARY KEY, sent_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def _path():
    return os.getenv("DB_PATH", "data/rotina.db")


@contextmanager
def conn():
    p = _path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)


def _cols(model):
    return [f.name for f in fields(model) if f.name != "id"]


def _obj(model, row):
    d = dict(row)
    for f in fields(model):
        if f.type in ("bool", bool) and f.name in d:
            d[f.name] = bool(d[f.name])
    return model(**d)


# ---------- CRUD genérico (events, routines, tasks) ----------
def list_(table):
    order = {"events": "date, start", "routines": "start", "tasks": "deadline"}[table]
    with conn() as c:
        return [_obj(MODELS[table], r) for r in c.execute(f"SELECT * FROM {table} ORDER BY {order}")]


def insert(table, obj):
    cols = _cols(MODELS[table])
    d = asdict(obj)
    with conn() as c:
        cur = c.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [d[k] for k in cols])
        obj.id = cur.lastrowid
    return obj


def update(table, oid, obj):
    cols = _cols(MODELS[table])
    d = asdict(obj)
    with conn() as c:
        c.execute(f"UPDATE {table} SET {','.join(f'{k}=?' for k in cols)} WHERE id=?",
                  [d[k] for k in cols] + [oid])
    obj.id = oid
    return obj


def delete(table, oid):
    with conn() as c:
        c.execute(f"DELETE FROM {table} WHERE id=?", (oid,))


# ---------- Configurações ----------
def get_settings() -> Settings:
    with conn() as c:
        r = c.execute("SELECT value FROM kv WHERE key='settings'").fetchone()
    base = asdict(Settings())
    if r:
        base.update({k: v for k, v in json.loads(r["value"]).items() if k in base})
    return Settings(**base)


def save_settings(s: Settings):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO kv (key, value) VALUES ('settings', ?)", (json.dumps(asdict(s)),))


# ---------- Plano ----------
def plan_between(start: str, end: str) -> list[PlanItem]:
    with conn() as c:
        rows = c.execute("SELECT * FROM plan_items WHERE date BETWEEN ? AND ? ORDER BY date, start",
                         (start, end))
        return [_obj(PlanItem, r) for r in rows]


def done_minutes() -> dict[int, int]:
    q = """SELECT ref_id, SUM((CAST(substr(end,1,2) AS INT)*60 + CAST(substr(end,4,2) AS INT))
                            -(CAST(substr(start,1,2) AS INT)*60 + CAST(substr(start,4,2) AS INT)))
           FROM plan_items WHERE kind='tarefa' AND done=1 GROUP BY ref_id"""
    with conn() as c:
        return {r[0]: r[1] for r in c.execute(q)}


def replace_future_plan(today: str, now_hm: str, items: list[PlanItem]):
    """Apaga o que ainda não aconteceu (e não foi marcado como feito) e grava o plano novo."""
    with conn() as c:
        c.execute("""DELETE FROM plan_items WHERE done=0 AND
                     (date > ? OR (date = ? AND end > ?))""", (today, today, now_hm))
        c.executemany("INSERT INTO plan_items (date,start,end,title,kind,ref_id,done) VALUES (?,?,?,?,?,?,0)",
                      [(i.date, i.start, i.end, i.title, i.kind, i.ref_id) for i in items])


def set_done(pid: int, done: bool):
    with conn() as c:
        c.execute("UPDATE plan_items SET done=? WHERE id=?", (int(done), pid))


def clear_all():
    with conn() as c:
        for t in ("events", "routines", "tasks", "plan_items"):
            c.execute(f"DELETE FROM {t}")


# ---------- Alertas enviados ----------
def sent_keys() -> set[str]:
    with conn() as c:
        c.execute("DELETE FROM sent_alerts WHERE sent_at < datetime('now','-3 days')")
        return {r["key"] for r in c.execute("SELECT key FROM sent_alerts")}


def mark_sent(key: str):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO sent_alerts (key) VALUES (?)", (key,))
