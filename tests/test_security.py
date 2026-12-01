import os
import tempfile

os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))
os.environ.setdefault("WHATSAPP_PROVIDER", "console")
os.environ.setdefault("CHECK_EVERY_SECONDS", "3600")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.main import app, ics_token  # noqa: E402


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "segredo-da-sophia")
    main._attempts.clear()
    with TestClient(app) as c:
        yield c


def test_sem_login_bloqueia_app_e_api(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/api/events").status_code == 401
    assert client.get("/api/export").status_code == 401


def test_rotas_publicas(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/login").status_code == 200
    assert "Disallow: /" in client.get("/robots.txt").text
    assert client.get("/icon.svg").status_code == 200


def test_login_errado_e_certo(client):
    assert client.post("/api/login", json={"password": "errada"}).status_code == 401
    assert client.post("/api/login", json={"password": "segredo-da-sophia"}).json() == {"ok": True}
    assert client.get("/api/events").status_code == 200
    assert client.get("/").status_code == 200
    client.post("/api/logout")
    assert client.get("/api/events").status_code == 401


def test_limite_de_tentativas(client):
    for _ in range(8):
        assert client.post("/api/login", json={"password": "x"}).status_code == 401
    assert client.post("/api/login", json={"password": "segredo-da-sophia"}).status_code == 429


def test_calendario_com_token(client):
    assert client.get("/calendar.ics?token=errado", follow_redirects=False).status_code == 303
    r = client.get(f"/calendar.ics?token={ics_token()}")
    assert r.status_code == 200 and r.text.startswith("BEGIN:VCALENDAR")


def test_headers_de_seguranca(client):
    h = client.get("/healthz").headers
    assert h["x-frame-options"] == "DENY"
    assert h["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in h["content-security-policy"]


def test_url_do_ics_inclui_token(client):
    client.post("/api/login", json={"password": "segredo-da-sophia"})
    assert client.get("/api/ics-url").json()["url"].endswith(f"/calendar.ics?token={ics_token()}")


def test_escrita_invalida_o_cache_do_agendador(client):
    client.post("/api/login", json={"password": "segredo-da-sophia"})
    main.cache.dirty = False
    client.get("/api/events")
    assert main.cache.dirty is False
    client.post("/api/plan/generate", json={})
    assert main.cache.dirty is True


def test_backup_exporta_tudo(client):
    client.post("/api/login", json={"password": "segredo-da-sophia"})
    data = client.get("/api/export").json()
    assert {"settings", "events", "routines", "tasks", "plan"} <= data.keys()
