"""Entrada rápida em texto — cole o mês inteiro, uma linha por item.

Eventos (data fixa):     10/12 19:00-21:00 Prova de Redes
                         15/12/2026 14h-15h30 Dentista
Rotinas (toda semana):   seg-sex 08:00-14:00 Estágio ATI
                         seg,qua,sex 19:00-22:30 Faculdade
                         todo dia 06:30-07:15 Academia
                         dias úteis 22:30-23:00 Revisar o dia
Tarefas (horas até um prazo; o app encaixa nos horários livres):
                         tarefa: Estudar Redes | 10h | até 15/12 | alta
                         tarefa: Projeto POO | 6h30 | até 20/12 | noite
                         tarefa: Ler artigo | 90min | até 05/12 | a partir de 02/12
Linhas começando com # são ignoradas.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

from .models import Event, Routine, Task

TIME = r"(\d{1,2})(?:[:h](\d{2}))?h?"
SEP = r"\s*(?:-|–|às|as|a|até|ate)\s*"
RANGE = rf"{TIME}{SEP}{TIME}"
EVENT_RE = re.compile(rf"^(\d{{1,2}})/(\d{{1,2}})(?:/(\d{{2,4}}))?\s+{RANGE}\s+(.+)$", re.I)
ROUTINE_RE = re.compile(rf"^([a-zà-ú,\s\-]+?)\s+{RANGE}\s+(.+)$", re.I)
DAY = {"seg": 0, "ter": 1, "qua": 2, "qui": 3, "sex": 4, "sab": 5, "dom": 6}
PRIO = {"baixa": 1, "media": 2, "normal": 2, "alta": 3, "urgente": 3}
PREF = {"manha": "manha", "tarde": "tarde", "noite": "noite"}


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn").strip()


def _hm(h, m) -> str:
    h, m = int(h), int(m or 0)
    if h > 23 or m > 59:
        raise ValueError("horário inválido")
    return f"{h:02d}:{m:02d}"


def _date(d, m, y, today: date) -> str:
    if y:
        y = int(y)
        y = y + 2000 if y < 100 else y
        return date(y, int(m), int(d)).isoformat()
    dt = date(today.year, int(m), int(d))
    if dt < today - timedelta(days=7):
        dt = date(today.year + 1, int(m), int(d))
    return dt.isoformat()


def _days(spec: str) -> str:
    s = _norm(spec)
    if s in ("todo dia", "todos os dias", "diariamente", "diario"):
        return "0,1,2,3,4,5,6"
    if s in ("dias uteis", "dia util", "semana"):
        return "0,1,2,3,4"
    if s in ("fim de semana", "fds", "finais de semana"):
        return "5,6"
    out: set[int] = set()
    for part in re.split(r"\s*,\s*|\s+e\s+", s):
        rng = re.split(r"\s*(?:-|\sa\s|\sate\s)\s*", part)
        keys = [p[:3] for p in rng if p]
        if not keys or any(k not in DAY for k in keys):
            raise ValueError(f"dia desconhecido: '{part}'")
        if len(keys) == 2:
            a, b = DAY[keys[0]], DAY[keys[1]]
            out.update(range(a, b + 1) if a <= b else list(range(a, 7)) + list(range(0, b + 1)))
        else:
            out.add(DAY[keys[0]])
    return ",".join(map(str, sorted(out)))


def _duration(p: str) -> int | None:
    p = _norm(p).replace(" ", "")
    m = re.fullmatch(r"(\d+)h(\d{1,2})?(?:min)?", p)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    m = re.fullmatch(r"(\d+)(?:min|m)", p)
    return int(m.group(1)) if m else None


def _task(body: str, today: date) -> Task:
    parts = [p.strip() for p in body.split("|") if p.strip()]
    if not parts:
        raise ValueError("tarefa sem título")
    t = dict(title=parts[0], total_minutes=None, deadline=None)
    for p in parts[1:]:
        n = _norm(p)
        dur = _duration(p)
        dm = re.fullmatch(
            r"(?:(a partir de|desde|inicio)\s*)?(?:ate|prazo|entrega)?\s*(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", n
        )
        if dur:
            t["total_minutes"] = dur
        elif dm:
            iso = _date(dm.group(2), dm.group(3), dm.group(4), today)
            t["start_date" if dm.group(1) else "deadline"] = iso
        elif n in PRIO:
            t["priority"] = PRIO[n]
        elif n in PREF:
            t["preferred"] = PREF[n]
        else:
            raise ValueError(f"não entendi '{p}'")
    if not t["total_minutes"] or not t["deadline"]:
        raise ValueError("tarefa precisa de duração (ex: 10h) e prazo (ex: até 15/12)")
    return Task(**t)


def parse_text(text: str, today: date) -> dict:
    res = {"events": [], "routines": [], "tasks": [], "errors": []}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            low = _norm(line)
            if low.startswith(("tarefa:", "meta:", "estudar:")):
                res["tasks"].append(_task(line.split(":", 1)[1], today))
                continue
            m = EVENT_RE.match(line)
            if m:
                d, mo, y, h1, m1, h2, m2, title = m.groups()
                res["events"].append(
                    Event(title=title.strip(), date=_date(d, mo, y, today), start=_hm(h1, m1), end=_hm(h2, m2))
                )
                continue
            m = ROUTINE_RE.match(line)
            if m:
                spec, h1, m1, h2, m2, title = m.groups()
                res["routines"].append(
                    Routine(title=title.strip(), start=_hm(h1, m1), end=_hm(h2, m2), days=_days(spec))
                )
                continue
            raise ValueError("formato não reconhecido")
        except ValueError as e:
            res["errors"].append(f"Linha {n}: {e} → {line}")
    return res
