"""Entrada rápida em texto — cole o mês inteiro, uma linha por item.

Eventos (data fixa):     10/12 19:00-21:00 Prova de Redes
                         15/12/2026 14h-15h30 Dentista
                         31/12 22:00-00:00 Réveillon        (fim 00:00 = meia-noite)
Rotinas (toda semana):   seg-sex 08:00-14:00 Estágio ATI
                         segunda a sexta 08:00-14:00 Estágio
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
from dataclasses import dataclass
from datetime import date, timedelta

from .models import Event, Routine, Task

MAX_LINE = 300
MAX_TITLE = 200
MAX_TASK_MINUTES = 500 * 60

TIME = r"(\d{1,2})(?:[:h](\d{2}))?h?"
SEP = r"\s*(?:-|–|às|as|a|até|ate)\s*"
RANGE = rf"{TIME}{SEP}{TIME}"
EVENT_RE = re.compile(rf"^(\d{{1,2}})/(\d{{1,2}})(?:/(\d{{2,4}}))?\s+{RANGE}\s+(.+)$", re.I)
ROUTINE_RE = re.compile(rf"^([a-zà-ú,\-]+(?:\s+[a-zà-ú,\-]+)*?)\s+{RANGE}\s+(.+)$", re.I)

DAY_NAMES = {
    **dict.fromkeys(("seg", "segunda"), 0),
    **dict.fromkeys(("ter", "terca"), 1),
    **dict.fromkeys(("qua", "quarta"), 2),
    **dict.fromkeys(("qui", "quinta"), 3),
    **dict.fromkeys(("sex", "sexta"), 4),
    **dict.fromkeys(("sab", "sabado"), 5),
    **dict.fromkeys(("dom", "domingo"), 6),
}
DAY_GROUPS = {
    ("todo dia", "todos os dias", "diariamente", "diario"): "0,1,2,3,4,5,6",
    ("dias uteis", "dia util", "semana"): "0,1,2,3,4",
    ("fim de semana", "fds", "finais de semana"): "5,6",
}
PRIO = {"baixa": 1, "media": 2, "normal": 2, "alta": 3, "urgente": 3}
PREF = {"manha": "manha", "tarde": "tarde", "noite": "noite"}
TASK_DATE = re.compile(r"(?:(a partir de|desde|inicio)\s*)?(?:ate|prazo|entrega)?\s*(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?")


def _norm(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn").strip()


def _hm(h, m) -> str:
    h, m = int(h), int(m or 0)
    if h > 23 or m > 59:
        raise ValueError(f"horário inválido: {h}:{m:02d}")
    return f"{h:02d}:{m:02d}"


def _time_range(h1, m1, h2, m2, *, allow_overnight: bool) -> tuple[str, str]:
    start, end = _hm(h1, m1), _hm(h2, m2)
    if start == end:
        raise ValueError("início e fim iguais")
    if end < start and not (allow_overnight or end == "00:00"):
        raise ValueError(f"fim ({end}) antes do início ({start}) — para passar da meia-noite use 00:00")
    return start, end


def _title(raw: str) -> str:
    title = raw.strip()
    if not title:
        raise ValueError("falta o título")
    if len(title) > MAX_TITLE:
        raise ValueError(f"título muito longo (máx. {MAX_TITLE} caracteres)")
    return title


def _make_date(d, m, y) -> date:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        raise ValueError(f"data inválida: {int(d):02d}/{int(m):02d}") from None


def _year(y) -> int:
    y = int(y)
    return y + 2000 if y < 100 else y


def _date(d, m, y, today: date) -> str:
    """Sem ano: o próximo dia/mês a partir de uma semana atrás (dezembro → janeiro vira o ano seguinte)."""
    if y:
        return _make_date(d, m, _year(y)).isoformat()
    dt = _make_date(d, m, today.year)
    if dt < today - timedelta(days=7):
        dt = _make_date(d, m, today.year + 1)
    return dt.isoformat()


def _days(spec: str) -> str:
    s = _norm(spec).replace("-feira", "")
    for names, days in DAY_GROUPS.items():
        if s in names:
            return days
    out: set[int] = set()
    for part in re.split(r"\s*,\s*|\s+e\s+", s):
        ends = [p for p in re.split(r"\s*-\s*|\s+a\s+|\s+ate\s+", part) if p]
        if not 1 <= len(ends) <= 2 or any(p not in DAY_NAMES for p in ends):
            raise ValueError(f"dia desconhecido: '{part}' (use seg, ter, qua, qui, sex, sáb, dom)")
        if len(ends) == 2:
            a, b = DAY_NAMES[ends[0]], DAY_NAMES[ends[1]]
            out.update(range(a, b + 1) if a <= b else [*range(a, 7), *range(0, b + 1)])
        else:
            out.add(DAY_NAMES[ends[0]])
    return ",".join(map(str, sorted(out)))


def _duration(p: str) -> int | None:
    p = _norm(p).replace(" ", "")
    m = re.fullmatch(r"(\d+)h(\d{1,2})?(?:min)?", p)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    m = re.fullmatch(r"(\d+)(?:min|m)", p)
    return int(m.group(1)) if m else None


@dataclass
class _RawDate:
    d: str
    m: str
    y: str | None


def _task(body: str, today: date) -> Task:
    parts = [p.strip() for p in body.split("|") if p.strip()]
    if not parts:
        raise ValueError("tarefa sem título")
    fields: dict = {"title": _title(parts[0])}
    deadline_raw = start_raw = None
    for p in parts[1:]:
        n = _norm(p)
        if (dur := _duration(p)) is not None:
            if not 0 < dur <= MAX_TASK_MINUTES:
                raise ValueError(f"duração inválida: '{p}'")
            fields["total_minutes"] = dur
        elif dm := TASK_DATE.fullmatch(n):
            raw = _RawDate(dm.group(2), dm.group(3), dm.group(4))
            if dm.group(1):
                start_raw = raw
            else:
                deadline_raw = raw
        elif n in PRIO:
            fields["priority"] = PRIO[n]
        elif n in PREF:
            fields["preferred"] = PREF[n]
        else:
            raise ValueError(f"não entendi '{p}'")
    if "total_minutes" not in fields or deadline_raw is None:
        raise ValueError("tarefa precisa de duração (ex: 10h) e prazo (ex: até 15/12)")

    deadline = date.fromisoformat(_date(deadline_raw.d, deadline_raw.m, deadline_raw.y, today))
    fields["deadline"] = deadline.isoformat()
    if start_raw:
        # "a partir de" sem ano: o mesmo ano do prazo (ou o anterior, se cair depois do prazo)
        year = _year(start_raw.y) if start_raw.y else deadline.year
        start = _make_date(start_raw.d, start_raw.m, year)
        if not start_raw.y and start > deadline:
            start = _make_date(start_raw.d, start_raw.m, year - 1)
        if start > deadline:
            raise ValueError("'a partir de' depois do prazo")
        fields["start_date"] = start.isoformat()
    return Task(**fields)


def parse_text(text: str, today: date) -> dict:
    res: dict = {"events": [], "routines": [], "tasks": [], "errors": []}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if len(line) > MAX_LINE:
                raise ValueError(f"linha muito longa (máx. {MAX_LINE} caracteres)")
            if _norm(line).startswith(("tarefa:", "meta:", "estudar:")):
                res["tasks"].append(_task(line.split(":", 1)[1], today))
            elif m := EVENT_RE.match(line):
                d, mo, y, h1, m1, h2, m2, title = m.groups()
                start, end = _time_range(h1, m1, h2, m2, allow_overnight=False)
                res["events"].append(Event(title=_title(title), date=_date(d, mo, y, today), start=start, end=end))
            elif m := ROUTINE_RE.match(line):
                spec, h1, m1, h2, m2, title = m.groups()
                start, end = _time_range(h1, m1, h2, m2, allow_overnight=True)
                res["routines"].append(Routine(title=_title(title), start=start, end=end, days=_days(spec)))
            else:
                raise ValueError("formato não reconhecido")
        except ValueError as e:
            res["errors"].append(f"Linha {n}: {e} → {line[:80]}")
    return res
