"""Exporta a rotina como calendário .ics (Google Agenda, Apple, Outlook)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from .alerts import item_window
from .models import PlanItem

UTC = UTC


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _dt(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def build_ics(items: list[PlanItem], tz, minutes_before_end: list[int], name="Minha Rotina") -> str:
    stamp = _dt(datetime.now(UTC))
    L = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//RotinaPlus//PT-BR//",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_esc(name)}",
        f"X-WR-TIMEZONE:{tz}",
    ]
    for it in items:
        s, e = item_window(it, tz)
        uid = hashlib.sha1(f"{it.date}|{it.start}|{it.end}|{it.title}".encode(), usedforsecurity=False).hexdigest()
        L += [
            "BEGIN:VEVENT",
            f"UID:{uid}@rotina-plus",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_dt(s)}",
            f"DTEND:{_dt(e)}",
            f"SUMMARY:{_esc(it.title)}",
            f"CATEGORIES:{it.kind.upper()}",
            f"DESCRIPTION:{_esc('Gerado pelo Rotina+')}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_esc('Começa: ' + it.title)}",
            "TRIGGER:-PT0M",
            "END:VALARM",
        ]
        if it.kind != "pausa":
            for m in minutes_before_end:
                if (e - s).total_seconds() > m * 60:
                    L += [
                        "BEGIN:VALARM",
                        "ACTION:DISPLAY",
                        f"DESCRIPTION:{_esc(f'Faltam {m} min: ' + it.title)}",
                        f"TRIGGER;RELATED=END:-PT{m}M",
                        "END:VALARM",
                    ]
        L.append("END:VEVENT")
    L.append("END:VCALENDAR")
    return "\r\n".join(L) + "\r\n"
