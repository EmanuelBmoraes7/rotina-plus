"""Gera a rotina dia a dia, hora a hora (lógica pura, sem I/O).

Para cada dia do intervalo:
1. Monta os blocos fixos: eventos, rotinas semanais, almoço e o que já foi feito.
2. Calcula as janelas livres entre o começo e o fim do dia, com um respiro entre blocos.
3. Preenche as janelas com tarefas. Em cada horário escolhe, nesta ordem:
   período preferido → urgência (prazo hoje ou amanhã) → prioridade → prazo mais próximo →
   alternar com a tarefa anterior. Respeita o tamanho do bloco, a cota diária da tarefa e
   o limite de foco do dia.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import NamedTuple

from .models import Event, PlanItem, Routine, Settings, Task
from .timeutil import DAY_MINUTES, br_date, ceil5, fmt_dur, span, to_hm, to_min

PERIODS = {"manha": (300, 720), "tarde": (720, 1080), "noite": (1080, DAY_MINUTES)}
PERIOD_STARTS = (720, 1080)
MAX_HORIZON_DAYS = 120


class Block(NamedTuple):
    start: int
    end: int
    title: str
    kind: str
    ref_id: int | None


def subtract(free: list[tuple[int, int]], busy: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Remove os intervalos ocupados das janelas livres."""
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


def _crosses_midnight(start: str, end: str) -> bool:
    return to_min(end) < to_min(start)


def fixed_for_day(d: date, events: list[Event], routines: list[Routine], settings: Settings) -> list[Block]:
    """Blocos fixos do dia. Um bloco que passa da meia-noite vira dois: até 24:00 e a partir de 00:00."""
    ds, prev_ds = d.isoformat(), (d - timedelta(days=1)).isoformat()
    out: list[Block] = []
    for e in events:
        s, en = to_min(e.start), to_min(e.end)
        if e.date == ds and en != s:
            out.append(Block(s, en if en > s else DAY_MINUTES, e.title, "evento", e.id))
        if e.date == prev_ds and _crosses_midnight(e.start, e.end) and en > 0:
            out.append(Block(0, en, e.title, "evento", e.id))

    weekday, prev_weekday = d.weekday(), (d - timedelta(days=1)).weekday()
    for r in routines:
        s, en = to_min(r.start), to_min(r.end)
        if not r.active or s == en:
            continue
        days = r.day_list()
        if weekday in days:
            out.append(Block(s, en if en > s else DAY_MINUTES, r.title, "rotina", r.id))
        if prev_weekday in days and _crosses_midnight(r.start, r.end) and en > 0:
            out.append(Block(0, en, r.title, "rotina", r.id))

    if settings.lunch_start and settings.lunch_end:
        ls, le = to_min(settings.lunch_start), to_min(settings.lunch_end)
        if le > ls and not any(b.start < le and ls < b.end for b in out):
            out.append(Block(ls, le, "Almoço", "pausa", None))
    return sorted(out)


def _pref_ok(t: Task, minute: int) -> bool:
    p = (t.preferred or "qualquer").lower().replace("ã", "a")
    if p not in PERIODS:
        return True
    a, b = PERIODS[p]
    return a <= minute < b


def _quota(t: Task, rem: int, d: date, spread: bool) -> int:
    """Quanto da tarefa fazer neste dia. Com `spread`, divide o restante pelos dias até o prazo
    (deixando 1 dia de folga), recalculado todo dia: se um dia lotar, os próximos compensam."""
    if not spread or rem <= 0:
        return t.max_per_day
    first = max(d, date.fromisoformat(t.start_date)) if t.start_date else d
    days_left = (date.fromisoformat(t.deadline) - first).days + 1
    if days_left <= 0:
        return t.max_per_day
    eff = days_left - 1 if days_left > 2 else days_left
    q = -(-rem // eff)
    q = -(-q // 15) * 15  # múltiplo de 15 min
    q = max(q, min(t.min_block, rem))
    return min(q, t.max_per_day)


@dataclass
class _DayState:
    """O que já foi usado num dia: minutos de foco e por tarefa."""

    focus: int = 0
    used: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    last: int | None = None


def _candidates(tasks: list[Task], rem: dict, quota: dict, state: _DayState, ds: str, minute: int, urgent_until: str):
    cands = [
        t
        for t in tasks
        if rem[t.id] > 0
        and t.deadline >= ds
        and (not t.start_date or t.start_date <= ds)
        and state.used[t.id] < quota[t.id]
        and (_pref_ok(t, minute) or t.deadline == ds)  # fora do período preferido só no dia do prazo
    ]
    cands.sort(
        key=lambda t: (
            not _pref_ok(t, minute),
            t.deadline > urgent_until,  # prazo hoje/amanhã vem primeiro
            -t.priority,
            t.deadline,
            t.id == state.last,
            t.id or 0,
        )
    )
    return cands


def _fill_day(ds, free, tasks, rem, quota, state, settings, urgent_until) -> list[PlanItem]:
    items: list[PlanItem] = []
    cap, buf = settings.max_focus_per_day, settings.buffer_min
    for a, b in free:
        cur = ceil5(a)
        while cur < b and state.focus < cap:
            chosen = None
            for t in _candidates(tasks, rem, quota, state, ds, cur, urgent_until):
                size = min(t.max_block, rem[t.id], quota[t.id] - state.used[t.id], cap - state.focus, b - cur)
                if size > 0 and size >= min(t.min_block, rem[t.id]):
                    chosen = (t, size)
                    break
            if not chosen:  # nada cabe agora: tenta a partir do próximo período (ex.: tarefa só de noite)
                nxt = [p for p in PERIOD_STARTS if p > cur]
                if not nxt or nxt[0] >= b:
                    break
                cur = nxt[0]
                continue
            t, size = chosen
            items.append(PlanItem(ds, to_hm(cur), to_hm(cur + size), t.title, "tarefa", t.id))
            rem[t.id] -= size
            state.used[t.id] += size
            state.focus += size
            state.last = t.id
            cur = ceil5(cur + size + buf)
    return items


def generate_plan(
    start: datetime,
    end_date: date,
    events: list[Event],
    routines: list[Routine],
    tasks: list[Task],
    settings: Settings,
    done_minutes: dict[int, int] | None = None,
    kept: list[PlanItem] | None = None,
) -> tuple[list[PlanItem], list[str]]:
    """Planeja de `start` (agora) até `end_date` (estendido até o último prazo, máx. 120 dias).

    `done_minutes`: minutos já feitos por tarefa (descontados do total).
    `kept`: blocos que continuam valendo (os já feitos) — ocupam horário e contam no dia.
    """
    done_minutes = done_minutes or {}
    kept_by_day: dict[str, list[PlanItem]] = defaultdict(list)
    for k in kept or []:
        kept_by_day[k.date].append(k)

    rem = {t.id: max(0, t.total_minutes - done_minutes.get(t.id, 0)) for t in tasks}
    today = start.date()
    now_min = start.hour * 60 + start.minute
    items: list[PlanItem] = []
    warnings = [
        f"Prazo já passou: '{t.title}' ({fmt_dur(rem[t.id])} pendentes)"
        for t in tasks
        if rem[t.id] > 0 and t.deadline < today.isoformat()
    ]

    pending = [date.fromisoformat(t.deadline) for t in tasks if rem[t.id] > 0 and t.deadline >= today.isoformat()]
    horizon = today + timedelta(days=MAX_HORIZON_DAYS)
    end_date = min(max([end_date, *pending]), horizon)

    d = today
    while d <= end_date:
        ds, is_today = d.isoformat(), d == today
        fixed = fixed_for_day(d, events, routines, settings)
        items += [
            PlanItem(ds, to_hm(b.start), to_hm(b.end), b.title, b.kind, b.ref_id)
            for b in fixed
            if not (is_today and b.end <= now_min)
        ]

        state = _DayState()
        busy = [(b.start, b.end) for b in fixed]
        for k in kept_by_day.get(ds, []):
            busy.append((to_min(k.start), to_min(k.end)))
            if k.kind == "tarefa" and k.ref_id is not None:
                state.used[k.ref_id] += span(k.start, k.end)
                state.focus += span(k.start, k.end)

        ws, we = to_min(settings.day_start), to_min(settings.day_end)
        if is_today:
            ws = max(ws, ceil5(now_min + 1))
        buf = settings.buffer_min
        free = subtract([(ws, we)] if we > ws else [], [(max(0, s - buf), min(DAY_MINUTES, e + buf)) for s, e in busy])

        quota = {t.id: _quota(t, rem[t.id], d, settings.spread) for t in tasks}
        urgent_until = (d + timedelta(days=1)).isoformat()
        items += _fill_day(ds, free, tasks, rem, quota, state, settings, urgent_until)
        d += timedelta(days=1)

    for t in tasks:
        if rem[t.id] > 0 and t.deadline >= today.isoformat():
            if date.fromisoformat(t.deadline) > horizon:
                warnings.append(
                    f"'{t.title}': prazo além de {MAX_HORIZON_DAYS} dias — será planejado mais perto da data."
                )
            else:
                warnings.append(
                    f"Não coube: '{t.title}' — faltam {fmt_dur(rem[t.id])} até {br_date(t.deadline)}. "
                    "Aumente o foco diário, o limite por dia da tarefa, o fim do dia ou o prazo."
                )
    items.sort(key=lambda i: (i.date, i.start, i.end))
    return items, warnings
