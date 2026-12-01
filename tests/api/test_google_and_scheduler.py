"""Google Agenda pela API (cliente falso) e ciclo de vida do agendador."""

import asyncio

from app.infra import gcal
from app.scheduler import AlertScheduler
from tests.unit.test_gcal import FakeCal


def _google_event(gid, title, start, end):
    return {"id": gid, "summary": title, "start": {"dateTime": start}, "end": {"dateTime": end}}


def test_sem_autorizacao_responde_400(client):
    assert client.post("/api/gcal/push").status_code == 400
    assert client.post("/api/gcal/pull").status_code == 400


def test_pull_sincroniza_novos_alterados_e_removidos(client, monkeypatch):
    today = client.app.state.config.now().date().isoformat()
    fake = FakeCal(
        [
            _google_event("g1", "Dentista", f"{today}T15:00:00-03:00", f"{today}T16:00:00-03:00"),
            _google_event("g2", "Reunião", f"{today}T17:00:00-03:00", f"{today}T18:00:00-03:00"),
        ]
    )
    monkeypatch.setattr(gcal, "get_service", lambda cfg: fake)
    assert client.post("/api/gcal/pull").json() == {"imported": 2, "updated": 0, "removed": 0}

    fake.store["g1"]["start"]["dateTime"] = f"{today}T15:30:00-03:00"  # remarcado no Google
    del fake.store["g2"]  # cancelado no Google
    assert client.post("/api/gcal/pull").json() == {"imported": 0, "updated": 1, "removed": 1}
    events = client.get("/api/events").json()
    assert [(e["title"], e["start"]) for e in events] == [("Dentista", "15:30")]


def test_push_envia_plano_sem_devolver_o_que_veio_do_google(client, monkeypatch):
    today = client.app.state.config.now().date().isoformat()
    fake = FakeCal([_google_event("g1", "Dentista", f"{today}T23:00:00-03:00", f"{today}T23:30:00-03:00")])
    monkeypatch.setattr(gcal, "get_service", lambda cfg: fake)
    client.post("/api/gcal/pull")
    client.post("/api/import", json={"text": "todo dia 23:40-23:50 Escovar os dentes"})
    r = client.post("/api/gcal/push").json()
    titles = {b["summary"] for b in fake.inserted}
    assert r["created"] >= 1 and "Escovar os dentes" in titles and "Dentista" not in titles


def test_agendador_inicia_e_para(make_config):
    cfg = make_config(check_every_seconds=5)

    class Count:
        n = 0

    async def run():
        s = AlertScheduler(cfg, None)

        async def fake_tick(now=None):
            Count.n += 1
            if Count.n == 1:
                raise RuntimeError("erro num ciclo não derruba o laço")
            return 0

        s.tick = fake_tick
        s.cfg = cfg
        s.start()
        s.start()  # idempotente
        await asyncio.sleep(0.05)
        await s.stop()
        await s.stop()  # idempotente
        return s

    from app.infra import db

    db.configure(cfg.database_url, cfg.db_path)
    asyncio.run(run())
    assert Count.n >= 1


def test_app_com_agendador_ligado_sobe_e_desliga(make_client):
    c = make_client(scheduler_enabled=True, check_every_seconds=5)
    assert c.get("/healthz").status_code == 200
    assert c.app.state.scheduler._task is not None
