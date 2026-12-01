import os
import tempfile
from types import SimpleNamespace

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["WHATSAPP_PROVIDER"] = "console"
os.environ["CHECK_EVERY_SECONDS"] = "3600"

from datetime import date  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import gcal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import PlanItem  # noqa: E402

TXT = """seg-sex 08:00-14:00 Estágio
10/12 19:00-21:00 Prova
tarefa: Estudar | 5h | até 20/12 | alta"""


def test_fluxo_completo():
    with TestClient(app) as c:
        r = c.post("/api/import", json={"text": TXT, "replace": True}).json()
        assert (r["events"], r["routines"], r["tasks"]) == (1, 1, 1)
        assert r["plan"]["created"] > 0 and r["plan"]["warnings"] == []

        plan = c.get("/api/plan", params={"start": "2026-01-01", "end": "2027-12-31"}).json()
        tarefas = [p for p in plan if p["kind"] == "tarefa"]
        assert (
            sum(
                int(p["end"][:2]) * 60 + int(p["end"][3:]) - int(p["start"][:2]) * 60 - int(p["start"][3:])
                for p in tarefas
            )
            == 300
        )

        # marca um bloco como feito e regera: total continua 5h
        c.patch(f"/api/plan/{tarefas[0]['id']}", json={"done": True})
        c.post("/api/plan/generate", json={})
        plan2 = c.get("/api/plan", params={"start": "2026-01-01", "end": "2027-12-31"}).json()
        t2 = [p for p in plan2 if p["kind"] == "tarefa"]
        assert (
            sum(int(p["end"][:2]) * 60 + int(p["end"][3:]) - int(p["start"][:2]) * 60 - int(p["start"][3:]) for p in t2)
            == 300
        )

        ics = c.get("/calendar.ics")
        assert ics.status_code == 200 and "BEGIN:VEVENT" in ics.text
        assert c.post("/api/test").json() == {"ok": True}
        assert (
            c.post(
                "/api/events", json={"title": "x", "date": "2026-12-01", "start": "25:00", "end": "10:00"}
            ).status_code
            == 422
        )
        s = c.get("/api/settings").json()
        s["max_focus_per_day"] = 60
        assert c.put("/api/settings", json=s).json()["max_focus_per_day"] == 60
        assert c.get("/").status_code == 200


def test_gcal_sem_autorizacao_retorna_400():
    with TestClient(app) as c:
        r = c.post("/api/gcal/push")
        assert r.status_code == 400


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
