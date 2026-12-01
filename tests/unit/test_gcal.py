"""Integração com o Google Agenda usando um cliente falso (sem rede)."""

from datetime import date
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.core.models import PlanItem
from app.infra import gcal


class FakeCal:
    def __init__(self, existing):
        self.store = {e["id"]: e for e in existing}
        self.inserted = []

    def events(self):
        return self

    def list(self, **kw):
        items = list(self.store.values())
        if kw.get("privateExtendedProperty"):
            items = [e for e in items if e.get("extendedProperties", {}).get("private", {}).get(gcal.TAG)]
        return SimpleNamespace(execute=lambda: {"items": items})

    def delete(self, calendarId, eventId):
        return SimpleNamespace(execute=lambda: self.store.pop(eventId))

    def insert(self, calendarId, body):
        self.inserted.append(body)
        return SimpleNamespace(execute=lambda: body)


def test_gcal_push_substitui_e_pull_ignora_proprios():
    tz = ZoneInfo("America/Araguaina")
    fake = FakeCal(
        [
            {"id": "a", "extendedProperties": {"private": {gcal.TAG: "1"}}},
            {
                "id": "b",
                "summary": "Consulta",
                "start": {"dateTime": "2026-12-03T10:00:00-03:00"},
                "end": {"dateTime": "2026-12-03T11:00:00-03:00"},
            },
        ]
    )
    items = [
        PlanItem("2026-12-01", "14:00", "15:00", "Estudar", "tarefa", 1),
        PlanItem("2026-12-01", "12:00", "13:00", "Almoço", "pausa"),
    ]
    r = gcal.push_plan(fake, items, tz, date(2026, 12, 1), date(2026, 12, 31))
    assert r == {"removed": 1, "created": 1}
    assert fake.inserted[0]["start"]["dateTime"].startswith("2026-12-01T14:00")
    evs = gcal.pull_events(fake, tz, date(2026, 12, 1), date(2026, 12, 31))
    assert [(e.title, e.date, e.start, e.end) for e in evs] == [("Consulta", "2026-12-03", "10:00", "11:00")]
