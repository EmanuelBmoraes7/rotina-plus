"""Quais avisos de WhatsApp disparar agora (lógica pura)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, tzinfo

from .models import Alert, PlanItem, Settings
from .timeutil import window

EMOJI = {"evento": "📌", "rotina": "🔁", "tarefa": "🎯", "pausa": "🍽️"}
TOLERANCE_MIN = 3  # aviso atrasado até 3 min ainda é enviado; depois disso é descartado


def item_window(it: PlanItem, tz: tzinfo) -> tuple[datetime, datetime]:
    return window(it.date, it.start, it.end, tz)


def _next_day(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def alerts_for_item(
    it: PlanItem,
    st: Settings,
    tz: tzinfo,
    next_item: PlanItem | None = None,
    *,
    continues_tomorrow: bool = False,
    continued_from_yesterday: bool = False,
) -> list[Alert]:
    """Avisos de um bloco. Uma atividade que passa da meia-noite vira dois blocos
    (até 24:00 e a partir de 00:00): só o começo do primeiro e o fim do segundo avisam."""
    if it.done:
        return []
    s, e = item_window(it, tz)
    base = f"{it.date}|{it.start}|{it.end}|{it.title}"
    em = EMOJI.get(it.kind, "▶️")
    out: list[Alert] = []
    if st.notify_start and not continued_from_yesterday:
        hi = f"Oi, {st.user_name.strip()}! ✨\n" if st.user_name.strip() else ""
        out.append(Alert(f"{base}|start", s, f"{hi}{em} *Agora:* {it.title}\n🕒 {it.start} → {it.end}"))
    if it.kind == "pausa" or continues_tomorrow:
        return out
    for m in st.minutes_before_end():
        w = e - timedelta(minutes=m)
        if w > s:
            text = f"⏳ *Faltam {m} min* para terminar: {it.title}\n🏁 Termina às {it.end}"
            out.append(Alert(f"{base}|before:{m}", w, text))
    if st.notify_end:
        nxt = f"\n➡️ Próxima: *{next_item.title}* às {next_item.start}" if next_item else ""
        out.append(Alert(f"{base}|end", e, f"✅ *Fim de:* {it.title}{nxt}"))
    return out


def due_alerts(
    items: list[PlanItem], st: Settings, now: datetime, sent: set[str], tolerance_min: int = TOLERANCE_MIN
) -> list[Alert]:
    tz = now.tzinfo
    today = now.date()
    days = {(today + timedelta(days=k)).isoformat() for k in (-1, 0, 1)}
    rel = sorted((i for i in items if i.date in days), key=lambda i: item_window(i, tz)[0])

    starts_at_midnight = {(i.date, i.title, i.kind) for i in rel if i.start == "00:00"}
    ends_at_midnight = {(_next_day(i.date), i.title, i.kind) for i in rel if i.end in ("24:00", "00:00")}

    due = []
    for idx, it in enumerate(rel):
        _, end = item_window(it, tz)
        nxt = next((j for j in rel[idx + 1 :] if item_window(j, tz)[0] >= end - timedelta(minutes=1)), None)
        flags = {
            "continues_tomorrow": it.end in ("24:00", "00:00")
            and (_next_day(it.date), it.title, it.kind) in starts_at_midnight,
            "continued_from_yesterday": it.start == "00:00" and (it.date, it.title, it.kind) in ends_at_midnight,
        }
        if flags["continues_tomorrow"]:
            nxt = None
        for a in alerts_for_item(it, st, tz, nxt, **flags):
            if a.key not in sent and a.when <= now <= a.when + timedelta(minutes=tolerance_min):
                due.append(a)
    return sorted(due, key=lambda a: a.when)
