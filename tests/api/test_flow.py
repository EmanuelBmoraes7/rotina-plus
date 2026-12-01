"""Fluxo principal: importar → gerar → consultar → marcar feito → regerar."""

TXT = """seg-sex 08:00-14:00 Estágio
10/12 19:00-21:00 Prova
tarefa: Estudar | 5h | até 20/12 | alta"""


def _task_minutes(plan) -> int:
    def m(hm):
        h, mi = map(int, hm.split(":"))
        return h * 60 + mi

    return sum(m(p["end"]) - m(p["start"]) for p in plan if p["kind"] == "tarefa")


def _all_plan(c):
    return c.get("/api/plan", params={"start": "2026-01-01", "end": "2028-12-31"}).json()


def test_importa_gera_e_reorganiza(client):
    r = client.post("/api/import", json={"text": TXT}).json()
    assert (r["events"], r["routines"], r["tasks"]) == (1, 1, 1)
    assert r["plan"]["created"] > 0 and r["plan"]["warnings"] == []
    plan = _all_plan(client)
    assert _task_minutes(plan) == 300

    first_task = next(p for p in plan if p["kind"] == "tarefa")
    client.patch(f"/api/plan/{first_task['id']}", json={"done": True})
    client.post("/api/plan/generate", json={})
    assert _task_minutes(_all_plan(client)) == 300  # o feito é mantido e só o resto é reorganizado


def test_crud_de_eventos(client):
    created = client.post(
        "/api/events", json={"title": "Dentista", "date": "2026-12-12", "start": "15:00", "end": "16:00"}
    )
    assert created.status_code == 201
    eid = created.json()["id"]
    upd = client.put(
        f"/api/events/{eid}", json={"title": "Dentista 🦷", "date": "2026-12-12", "start": "15:30", "end": "16:30"}
    )
    assert upd.json()["start"] == "15:30"
    assert (
        client.put(
            "/api/events/9999", json={"title": "x", "date": "2026-12-12", "start": "15:30", "end": "16:30"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/events/{eid}").status_code == 204
    assert client.get("/api/events").json() == []


def test_validacao(client):
    bad_time = {"title": "x", "date": "2026-12-01", "start": "25:00", "end": "10:00"}
    assert client.post("/api/events", json=bad_time).status_code == 422
    assert client.post("/api/tasks", json={"title": "x", "total_minutes": 60, "deadline": "amanhã"}).status_code == 422
    assert (
        client.post("/api/tasks", json={"title": "", "total_minutes": 60, "deadline": "2026-12-20"}).status_code == 422
    )


def test_configuracoes(client):
    s = client.get("/api/settings").json()
    s["max_focus_per_day"] = 60
    s["user_name"] = "Sophia"
    saved = client.put("/api/settings", json=s).json()
    assert (saved["max_focus_per_day"], saved["user_name"]) == (60, "Sophia")


def test_calendario_backup_e_whatsapp(client):
    client.post("/api/import", json={"text": TXT})
    ics = client.get("/calendar.ics")
    assert ics.status_code == 200 and "BEGIN:VEVENT" in ics.text
    backup = client.get("/api/export").json()
    assert {"settings", "events", "routines", "tasks", "plan"} <= backup.keys()
    assert client.post("/api/test").json() == {"ok": True}


def test_paginas_e_estaticos(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/manifest.webmanifest").json()["short_name"] == "Rotina+"
    assert client.get("/api/health").json()["version"]


def test_relogio_em_formato_que_todo_navegador_entende(logged_client):
    import re

    now = logged_client.get("/api/now").json()["now"]
    # 3 casas de milissegundo + fuso: o Date.parse do Safari antigo recusa 6 casas
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d", now), now


def test_manifest_tem_icones_png_que_existem(client):
    icons = client.get("/manifest.webmanifest").json()["icons"]
    pngs = [i for i in icons if i["type"] == "image/png"]
    assert {i["sizes"] for i in pngs} >= {"192x192", "512x512"}
    for icon in icons:
        assert client.get(icon["src"]).status_code == 200
