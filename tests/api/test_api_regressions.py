"""Regressões de API encontradas na revisão de código."""

import pytest


def test_importar_com_substituir_e_erro_nao_apaga_nada(client):
    client.post("/api/import", json={"text": "seg-sex 08:00-12:00 Trabalho"})
    r = client.post("/api/import", json={"text": "isso não é válido", "replace": True})
    assert r.status_code == 422
    assert len(client.get("/api/routines").json()) == 1


def test_importacao_e_atomica(client, monkeypatch):
    from app.infra import db

    real_insert = db.sa_insert
    calls = {"n": 0}

    def failing_insert(table):
        calls["n"] += 1
        if table is db.tasks:
            raise RuntimeError("falha no meio")
        return real_insert(table)

    client.post("/api/import", json={"text": "seg-sex 08:00-12:00 Trabalho"})
    monkeypatch.setattr(db, "sa_insert", failing_insert)
    with pytest.raises(RuntimeError):
        client.post(
            "/api/import", json={"text": "ter 10:00-11:00 Pilates\ntarefa: X | 1h | até 20/12", "replace": True}
        )
    monkeypatch.undo()
    assert [r["title"] for r in client.get("/api/routines").json()] == ["Trabalho"]


@pytest.mark.parametrize(
    "patch",
    [
        {"lunch_start": "12h"},
        {"day_start": "22:00", "day_end": "07:00"},
        {"alerts_before_end": "vinte"},
    ],
)
def test_configuracoes_invalidas_sao_rejeitadas(client, patch):
    s = client.get("/api/settings").json() | patch
    assert client.put("/api/settings", json=s).status_code == 422
    assert client.post("/api/plan/generate", json={}).status_code == 200


def test_put_parcial_de_configuracoes_nao_apaga_o_almoco(client):
    assert client.put("/api/settings", json={"user_name": "Sophia"}).json()["lunch_start"] == "12:00"


@pytest.mark.parametrize(
    "task",
    [
        {"min_block": 60, "max_block": 30},
        {"min_block": 60, "max_per_day": 30, "max_block": 60},
        {"start_date": "2026-12-25"},
        {"preferred": "madrugada"},
    ],
)
def test_tarefa_incoerente_e_rejeitada(client, task):
    body = {"title": "X", "total_minutes": 120, "deadline": "2026-12-20"} | task
    assert client.post("/api/tasks", json=body).status_code == 422


@pytest.mark.parametrize(
    "routine",
    [{"days": "seg"}, {"days": "0,9"}, {"start": "10:00", "end": "10:00"}],
)
def test_rotina_invalida_e_rejeitada(client, routine):
    body = {"title": "X", "start": "08:00", "end": "09:00", "days": "0,1"} | routine
    assert client.post("/api/routines", json=body).status_code == 422


def test_evento_com_fim_antes_do_inicio_e_rejeitado(client):
    bad = {"title": "X", "date": "2026-12-10", "start": "14:00", "end": "09:00"}
    assert client.post("/api/events", json=bad).status_code == 422
    ok = {"title": "Festa", "date": "2026-12-10", "start": "22:00", "end": "00:00"}
    assert client.post("/api/events", json=ok).status_code == 201


def test_so_tarefas_podem_ser_marcadas_e_id_inexistente_da_404(client):
    client.post("/api/import", json={"text": "todo dia 08:00-09:00 Café\ntarefa: Ler | 1h | até 20/12"})
    plan = client.get("/api/plan", params={"start": "2026-01-01", "end": "2028-12-31"}).json()
    rotina = next(p for p in plan if p["kind"] == "rotina")
    assert client.patch(f"/api/plan/{rotina['id']}", json={"done": True}).status_code == 400
    assert client.patch("/api/plan/999999", json={"done": True}).status_code == 404
