"""Quais avisos de WhatsApp disparar agora (lógica pura)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .models import Alert, PlanItem, Settings

EMOJI = {"evento": "📌", "rotina": "🔁", "tarefa": "🎯", "pausa": "🍽️"}


def item_window(it: PlanItem, tz) -> tuple[datetime, datetime]:
    d = date.fromisoformat(it.date)
    sh, sm = map(int, it.start.split(":"))
    eh, em = map(int, it.end.split(":"))
    s = datetime.combine(d, time(sh, sm), tzinfo=tz)
    e = datetime.combine(d, time(eh, em), tzinfo=tz)
    if e <= s:
        e += timedelta(days=1)
    return s, e


def alerts_for_item(it: PlanItem, st: Settings, tz, next_item: PlanItem | None = None) -> list[Alert]:
    if it.done:
        return []
    s, e = item_window(it, tz)
    base = f"{it.date}|{it.start}|{it.end}|{it.title}"
    em = EMOJI.get(it.kind, "▶️")
    out: list[Alert] = []
    if st.notify_start:
        hi = f"Oi, {st.user_name.strip()}! ✨\n" if st.user_name.strip() else ""
        out.append(Alert(f"{base}|start", s, f"{hi}{em} *Agora:* {it.title}\n🕒 {it.start} → {it.end}"))
    if it.kind == "pausa":
        return out
    for m in st.minutes_before_end():
        w = e - timedelta(minutes=m)
        if w > s:
            out.append(
                Alert(f"{base}|before:{m}", w, f"⏳ *Faltam {m} min* para terminar: {it.title}\n🏁 Termina às {it.end}")
            )
    if st.notify_end:
        nxt = f"\n➡️ Próxima: *{next_item.title}* às {next_item.start}" if next_item else ""
        out.append(Alert(f"{base}|end", e, f"✅ *Fim de:* {it.title}{nxt}"))
    return out


def due_alerts(
    items: list[PlanItem], st: Settings, now: datetime, sent: set[str], tolerance_min: int = 3
) -> list[Alert]:
    tz = now.tzinfo
    days = {
        now.date().isoformat(),
        (now.date() - timedelta(days=1)).isoformat(),
        (now.date() + timedelta(days=1)).isoformat(),
    }
    rel = sorted((i for i in items if i.date in days), key=lambda i: item_window(i, tz)[0])
    due = []
    for idx, it in enumerate(rel):
        _, end = item_window(it, tz)
        nxt = next((j for j in rel[idx + 1 :] if item_window(j, tz)[0] >= end - timedelta(minutes=1)), None)
        for a in alerts_for_item(it, st, tz, nxt):
            if a.key not in sent and a.when <= now <= a.when + timedelta(minutes=tolerance_min):
                due.append(a)
    return sorted(due, key=lambda a: a.when)
