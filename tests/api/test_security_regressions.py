"""Regressões da auditoria de segurança (cada teste falhava antes da correção)."""

import logging
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.web import security
from app.web.security import SESSION_COOKIE, ics_token
from tests.conftest import PASSWORD


def _fail(client, xff=None):
    headers = {"X-Forwarded-For": xff} if xff else {}
    return client.post("/api/login", json={"password": "errada"}, headers=headers).status_code


def test_ip_vem_do_ultimo_item_do_x_forwarded_for():
    class R:
        headers = {"x-forwarded-for": "1.2.3.4, 10.0.0.9"}
        client = None

    assert security.client_ip(R()) == "10.0.0.9"  # o último é o que o proxy do Render escreveu


def test_trocar_x_forwarded_for_nao_burla_o_limite(secure_client):
    codes = [_fail(secure_client, xff=f"10.0.0.{i}") for i in range(40)]
    assert 429 in codes  # limite global de tentativas também vale
    assert (
        secure_client.post(
            "/api/login", json={"password": PASSWORD}, headers={"X-Forwarded-For": "9.9.9.9"}
        ).status_code
        == 429
    )


def test_render_sem_senha_nao_sobe(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        Config.from_env()
    monkeypatch.setenv("APP_PASSWORD", "curta")
    with pytest.raises(RuntimeError, match="12"):
        Config.from_env()


def test_token_nao_ascii_no_ics_nao_quebra(secure_client):
    r = secure_client.get("/calendar.ics?token=%C3%A9", follow_redirects=False)
    assert r.status_code == 303


def test_corpo_grande_demais_e_recusado(secure_client):
    big = b'{"password":"' + b"x" * 200_000 + b'"}'
    r = secure_client.post("/api/login", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413

    def chunks():
        yield b'{"password":"'
        for _ in range(100):
            yield b"x" * 2048
        yield b'"}'

    r = secure_client.post("/api/login", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_header_range_e_ignorado(secure_client):
    many = "bytes=" + ",".join(f"{i}-{i + 1}" for i in range(0, 2000, 2))
    t = time.perf_counter()
    r = secure_client.get("/static/css/app.css", headers={"Range": many})
    assert r.status_code == 200 and time.perf_counter() - t < 1


def test_token_do_calendario_muda_quando_a_senha_muda(make_config):
    a = ics_token(make_config(app_password="senha-antiga-123"))
    b = ics_token(make_config(app_password="senha-nova-12345"))
    assert a != b


def test_sair_de_todos_os_aparelhos(make_client):
    phone = make_client(app_password=PASSWORD)
    phone.post("/api/login", json={"password": PASSWORD})
    laptop = TestClient(phone.app)
    laptop.post("/api/login", json={"password": PASSWORD})

    assert phone.post("/api/logout-all").status_code == 200
    assert laptop.get("/api/events").status_code == 401
    assert phone.get("/api/events").status_code == 401
    assert laptop.post("/api/login", json={"password": PASSWORD}).status_code == 200
    assert laptop.get("/api/events").status_code == 200


def test_geracao_com_fim_distante_e_limitada(logged_client):
    t = time.perf_counter()
    r = logged_client.post("/api/plan/generate", json={"end": "9999-12-31"})
    assert r.status_code == 200 and time.perf_counter() - t < 5


@pytest.mark.parametrize("bad", ["07:00\n", "7:00", "24:00"])
def test_horario_com_lixo_e_rejeitado(logged_client, bad):
    body = {"title": "X", "date": "2026-12-10", "start": bad, "end": "09:00"}
    assert logged_client.post("/api/events", json=body).status_code == 422


def test_datas_sao_normalizadas(logged_client):
    r = logged_client.post("/api/tasks", json={"title": "X", "total_minutes": 60, "deadline": "20261215"})
    assert r.status_code == 201 and r.json()["deadline"] == "2026-12-15"


def test_limites_de_tamanho(logged_client):
    huge = {"title": "X", "total_minutes": 10**9, "deadline": "2026-12-15"}
    assert logged_client.post("/api/tasks", json=huge).status_code == 422
    cat = {"title": "X", "date": "2026-12-10", "start": "08:00", "end": "09:00", "category": "c" * 100}
    assert logged_client.post("/api/events", json=cat).status_code == 422


def test_logs_nao_vazam_segredos(make_client):
    make_client()
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    rec = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("1.1.1.1", "GET", "/calendar.ics?token=SEGREDO", "1.1", 200),
        None,
    )
    security.RedactQueryString().filter(rec)
    assert "SEGREDO" not in rec.getMessage()


def test_cookie_invalido_de_outra_chave_nao_autentica(make_client):
    a = make_client(app_password=PASSWORD, secret_key="chave-a")
    a.post("/api/login", json={"password": PASSWORD})
    b = make_client(app_password=PASSWORD, secret_key="chave-b")
    b.cookies.set(SESSION_COOKIE, a.cookies.get(SESSION_COOKIE))
    assert b.get("/api/events").status_code == 401
