"""Utilitários de horário e data — a única implementação usada pelo app inteiro.

Convenção: horários são strings "HH:MM". Dentro de um dia, o fim pode ser "24:00"
(meia-noite do dia seguinte), para que blocos até a meia-noite durem o tempo certo.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, time, timedelta, tzinfo

DAY_MINUTES = 24 * 60


def to_min(hm: str) -> int:
    """'08:30' → 510; '24:00' → 1440."""
    h, m = hm.split(":")
    value = int(h) * 60 + int(m)
    if not 0 <= value <= DAY_MINUTES:
        raise ValueError(f"horário fora do dia: {hm}")
    return value


def to_hm(minutes: int) -> str:
    """510 → '08:30'; 1440 → '24:00' (limitado ao intervalo do dia)."""
    m = max(0, min(int(minutes), DAY_MINUTES))
    return f"{m // 60:02d}:{m % 60:02d}"


def span(start: str, end: str) -> int:
    """Duração em minutos de um bloco do mesmo dia (end pode ser '24:00')."""
    return to_min(end) - to_min(start)


def ceil5(minutes: int) -> int:
    return -(-minutes // 5) * 5


def fmt_dur(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h}h{m:02d}" if h and m else (f"{h}h" if h else f"{m}min")


def window(day: str, start: str, end: str, tz: tzinfo) -> tuple[datetime, datetime]:
    """Início e fim reais (com fuso) de um bloco. Fim <= início significa 'termina no dia seguinte'."""
    d = date.fromisoformat(day)
    midnight = datetime.combine(d, time(0, 0), tzinfo=tz)
    s = midnight + timedelta(minutes=to_min(start))
    e = midnight + timedelta(minutes=to_min(end))
    if e <= s:
        e += timedelta(days=1)
    return s, e


def end_of_month(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def br_date(iso: str) -> str:
    """'2026-12-09' → '09/12'."""
    return "/".join(reversed(iso.split("-")[1:]))
