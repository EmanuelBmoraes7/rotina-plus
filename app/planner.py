"""Gera a rotina dia a dia, hora a hora (lógica pura, sem I/O).

1. Coloca os blocos fixos (eventos do mês, rotinas semanais, almoço).
2. Calcula as janelas livres de cada dia (respeitando início/fim do dia e intervalos).
3. Encaixa as tarefas nas janelas livres por prazo mais próximo (EDF), prioridade e
   período preferido, respeitando limite por bloco, por tarefa/dia e de foco/dia.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from .models import Event, PlanItem, Routine, Settings, Task

PERIODS = {"manha": (300, 720), "tarde": (720, 1080), "noite": (1080, 1440)}
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def to_min(hm: str) -> int:
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


def to_hm(m: int) -> str:
    m = max(0, min(m, 1439))
    return f"{m // 60:02d}:{m % 60:02d}"


def ceil5(m: int) -> int:
    return -(-m // 5) * 5


def fmt_dur(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h}h{m:02d}" if h and m else (f"{h}h" if h else f"{m}min")


def subtract(free: list[tuple[int, int]], busy: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = []
    for a, b in free:
        segs = [(a, b)]
        for x, y in busy:
            nxt = []
            for s, e in segs:
                if y <= s or x >= e:
                    nxt.append((s, e))
                else:
                    if x > s:
                        nxt.append((s, x))
                    if y < e:
                        nxt.append((y, e))
            segs = nxt
        out += segs
    return sorted(s for s in out if s[1] > s[0])


def fixed_for_day(d: date, events: list[Event], routines: list[Routine],
                  settings: Settings) -> list[tuple[int, int, str, str, int | None]]:
    ds = d.isoformat()
    out = []
    for e in events:
        if e.date == ds:
            s, en = to_min(e.start), to_min(e.end)
            out.append((s, en if en > s else 1440, e.title, "evento", e.id))
    prev = (d - timedelta(days=1)).weekday()
    for r in routines:
        if not r.active:
            continue
        s, en = to_min(r.start), to_min(r.end)
        days = r.day_list()
        if d.weekday() in days:
            out.append((s, en if en > s else 1440, r.title, "rotina", r.id))
        if en <= s and prev in days:           # rotina que passou da meia-noite
            out.append((0, en, r.title, "rotina", r.id))
    if settings.lunch_start and settings.lunch_end:
        ls, le = to_min(settings.lunch_start), to_min(settings.lunch_end)
        if le > ls and not any(s < le and ls < e for s, e, *_ in out):
            out.append((ls, le, "Almoço", "pausa", None))
    return sorted(out)


def _pref_ok(t: Task, cur: int) -> bool:
    p = (t.preferred or "qualquer").lower().replace("ã", "a")
    if p not in PERIODS:
        return True
    a, b = PERIODS[p]
    return a <= cur < b


def _quota(t: Task, rem: int, d: date, spread: bool) -> int:
    """Quanto da tarefa fazer neste dia. Com `spread`, divide o restante pelos dias até o prazo
    (deixando 1 dia de folga) — recalculado todo dia, então se um dia lotar, os próximos compensam."""
    if not spread or rem <= 0:
        return t.max_per_day
    first = max(d, date.fromisoformat(t.start_date)) if t.start_date else d
    days_left = (date.fromisoformat(t.deadline) - first).days + 1
    if days_left <= 0:
        return t.max_per_day
    eff = days_left - 1 if days_left > 2 else days_left
    q = -(-rem // eff)
    q = -(-q // 15) * 15                       # arredonda p/ múltiplo de 15 min
    q = max(q, min(t.min_block, rem))
    return min(q, t.max_per_day)


def generate_plan(start: datetime, end_date: date, events: list[Event], routines: list[Routine],
                  tasks: list[Task], settings: Settings,
                  done_minutes: dict[int, int] | None = None) -> tuple[list[PlanItem], list[str]]:
    done_minutes = done_minutes or {}
    rem = {t.id: max(0, t.total_minutes - done_minutes.get(t.id, 0)) for t in tasks}
    buf = settings.buffer_min
    cap = settings.max_focus_per_day
    items: list[PlanItem] = []
    warnings: list[str] = []
    now_min = start.hour * 60 + start.minute

    for t in tasks:
        if rem[t.id] > 0 and t.deadline < start.date().isoformat():
            warnings.append(f"Prazo já passou: '{t.title}' ({fmt_dur(rem[t.id])} pendentes)")

    pending = [date.fromisoformat(t.deadline) for t in tasks
               if rem[t.id] > 0 and t.deadline >= start.date().isoformat()]
    if pending:  # vai até o prazo da última tarefa (máx. 120 dias)
        end_date = min(max([end_date] + pending), start.date() + timedelta(days=120))

    d = start.date()
    while d <= end_date:
        ds = d.isoformat()
        is_first = d == start.date()
        fixed = fixed_for_day(d, events, routines, settings)
        for s, e, title, kind, ref in fixed:
            if is_first and e <= now_min:
                continue
            items.append(PlanItem(ds, to_hm(s), to_hm(e), title, kind, ref))

        ws, we = to_min(settings.day_start), to_min(settings.day_end)
        if is_first:
            ws = max(ws, ceil5(now_min + 1))
        busy = [(max(0, s - buf), min(1440, e + buf)) for s, e, *_ in fixed]
        free = subtract([(ws, we)] if we > ws else [], busy)

        focus = 0
        used: dict[int, int] = defaultdict(int)
        quota = {t.id: _quota(t, rem[t.id], d, settings.spread) for t in tasks}
        last = None
        for a, b in free:
            cur = ceil5(a)
            while cur < b and focus < cap:
                cands = [t for t in tasks
                         if rem[t.id] > 0 and t.deadline >= ds
                         and (not t.start_date or t.start_date <= ds)
                         and used[t.id] < quota[t.id]
                         # período preferido é respeitado; só no dia do prazo vale qualquer horário
                         and (_pref_ok(t, cur) or t.deadline == ds)]
                # período preferido > prioridade > prazo mais próximo > alternar tarefas
                cands.sort(key=lambda t: (not _pref_ok(t, cur), -t.priority,
                                          t.deadline, t.id == last, t.id or 0))
                chosen = None
                for t in cands:
                    block = min(t.max_block, rem[t.id], quota[t.id] - used[t.id], cap - focus, b - cur)
                    if block > 0 and block >= min(t.min_block, rem[t.id]):
                        chosen = (t, block)
                        break
                if not chosen:
                    # nada cabe agora: pula para o próximo período (ex.: tarefa só de noite)
                    nxt = [p for p in (720, 1080) if p > cur]
                    if not nxt or nxt[0] >= b:
                        break
                    cur = nxt[0]
                    continue
                t, block = chosen
                items.append(PlanItem(ds, to_hm(cur), to_hm(cur + block), t.title, "tarefa", t.id))
                rem[t.id] -= block
                used[t.id] += block
                focus += block
                last = t.id
                cur = ceil5(cur + block + buf)
        d += timedelta(days=1)

    for t in tasks:
        if rem[t.id] > 0 and t.deadline >= start.date().isoformat():
            dl = "/".join(reversed(t.deadline.split("-")[1:]))
            warnings.append(f"Não coube: '{t.title}' — faltam {fmt_dur(rem[t.id])} até {dl}. "
                            "Aumente o foco diário, o limite por dia da tarefa, o fim do dia ou o prazo.")
    items.sort(key=lambda i: (i.date, i.start))
    return items, warnings
