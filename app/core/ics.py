"""Exporta a rotina como calendário .ics (RFC 5545) para Google Agenda, Apple e Outlook."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, tzinfo

from .models import PlanItem
from .timeutil import window

MAX_LINE_OCTETS = 75


def _esc(s: str) -> str:
    return (
        s.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "")
    )


def _fold(line: str) -> str:
    """Quebra linhas com mais de 75 bytes (RFC 5545 §3.1) sem partir caracteres UTF-8."""
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode())
        limit = MAX_LINE_OCTETS if not out else MAX_LINE_OCTETS - 1  # linhas de continuação começam com espaço
        if size + n > limit:
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    out.append(cur)
    return "\r\n ".join(out)


def _dt(d: datetime) -> str:
    return d.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _uid(it: PlanItem, index: int) -> str:
    raw = f"{it.date}|{it.start}|{it.end}|{it.kind}|{it.ref_id}|{it.title}|{index}"
    return hashlib.sha1(raw.encode(), usedforsecurity=False).hexdigest() + "@rotina-plus"


def _alarm(trigger: str, text: str) -> list[str]:
    return ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(text)}", trigger, "END:VALARM"]


def build_ics(items: list[PlanItem], tz: tzinfo, minutes_before_end: list[int], name: str = "Minha Rotina") -> str:
    stamp = _dt(datetime.now(UTC))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//RotinaPlus//PT-BR//",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_esc(name)}",
        f"X-WR-TIMEZONE:{tz}",
    ]
    for index, it in enumerate(items):
        s, e = window(it.date, it.start, it.end, tz)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{_uid(it, index)}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_dt(s)}",
            f"DTEND:{_dt(e)}",
            f"SUMMARY:{_esc(it.title)}",
            f"CATEGORIES:{it.kind.upper()}",
            f"DESCRIPTION:{_esc('Gerado pelo Rotina+')}",
            *_alarm("TRIGGER:-PT0M", "Começa: " + it.title),
        ]
        if it.kind != "pausa":
            for m in minutes_before_end:
                if (e - s).total_seconds() > m * 60:
                    lines += _alarm(f"TRIGGER;RELATED=END:-PT{m}M", f"Faltam {m} min: {it.title}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
