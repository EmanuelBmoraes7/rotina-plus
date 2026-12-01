"""Acesso: login uma vez por aparelho, sessão longa, segurança HTTP."""

import re

from app.config import Config
from app.web import security
from app.web.security import SESSION_COOKIE, ics_token
from tests.conftest import PASSWORD


def test_sem_login_bloqueia_app_e_api(secure_client):
    r = secure_client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert secure_client.get("/api/events").status_code == 401
    assert secure_client.get("/api/export").status_code == 401


def test_rotas_publicas(secure_client):
    assert secure_client.get("/healthz").json() == {"status": "ok"}
    assert secure_client.get("/login").status_code == 200
    assert secure_client.get("/static/js/login.js").status_code == 200
    assert "Disallow: /" in secure_client.get("/robots.txt").text


def test_login_errado_e_certo(secure_client):
    assert secure_client.post("/api/login", json={"password": "errada"}).status_code == 401
    assert secure_client.post("/api/login", json={"password": PASSWORD}).status_code == 200
    assert secure_client.get("/api/events").status_code == 200
    secure_client.post("/api/logout")
    assert secure_client.get("/api/events").status_code == 401


def test_sessao_dura_um_ano_e_se_renova_com_o_uso(secure_client, monkeypatch):
    r = secure_client.post("/api/login", json={"password": PASSWORD})
    cookie = r.headers["set-cookie"]
    assert SESSION_COOKIE in cookie and "httponly" in cookie.lower()
    assert int(re.search(r"Max-Age=(\d+)", cookie).group(1)) == 365 * 24 * 3600

    # dois dias depois, o primeiro acesso renova a validade por mais 1 ano
    real_time = security.time.time
    monkeypatch.setattr(security.time, "time", lambda: real_time() + 2 * 24 * 3600)
    renewed = secure_client.get("/api/events")
    assert renewed.status_code == 200 and "Max-Age=31536000" in renewed.headers["set-cookie"]


def test_ja_logada_vai_direto_pro_app(logged_client):
    r = logged_client.get("/login", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert logged_client.get("/api/session").json() == {"authenticated": True, "auth_enabled": True}


def test_trocar_a_senha_desloga_todos_os_aparelhos(make_client):
    old = make_client(app_password=PASSWORD)
    old.post("/api/login", json={"password": PASSWORD})
    cookie = old.cookies.get(SESSION_COOKIE)

    new = make_client(app_password="senha-nova")  # mesmo SECRET_KEY, senha trocada
    new.cookies.set(SESSION_COOKIE, cookie)
    assert new.get("/api/events").status_code == 401


def test_sessao_sobrevive_a_reinicio_do_servidor(make_client):
    a = make_client(app_password=PASSWORD)
    a.post("/api/login", json={"password": PASSWORD})
    cookie = a.cookies.get(SESSION_COOKIE)
    b = make_client(app_password=PASSWORD)  # "reinício": novo processo, mesma config
    b.cookies.set(SESSION_COOKIE, cookie)
    assert b.get("/api/events").status_code == 200


def test_limite_de_tentativas(secure_client):
    for _ in range(8):
        assert secure_client.post("/api/login", json={"password": "x"}).status_code == 401
    assert secure_client.post("/api/login", json={"password": PASSWORD}).status_code == 429


def test_calendario_com_token(secure_client):
    token = ics_token(secure_client.app.state.config)
    assert secure_client.get("/calendar.ics?token=errado", follow_redirects=False).status_code == 303
    assert secure_client.get(f"/calendar.ics?token={token}").text.startswith("BEGIN:VCALENDAR")


def test_url_do_ics_inclui_token(logged_client):
    token = ics_token(logged_client.app.state.config)
    assert logged_client.get("/api/ics-url").json()["url"].endswith(f"/calendar.ics?token={token}")


def test_headers_de_seguranca(secure_client):
    h = secure_client.get("/healthz").headers
    assert h["x-frame-options"] == "DENY"
    assert h["x-content-type-options"] == "nosniff"
    csp = h["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "script-src 'self';" in csp  # sem scripts inline


def test_escrita_invalida_o_cache_do_agendador(logged_client):
    cache = logged_client.app.state.scheduler.cache
    cache.dirty = False
    logged_client.get("/api/events")
    assert cache.dirty is False
    logged_client.post("/api/plan/generate", json={})
    assert cache.dirty is True


def test_config_le_variaveis_de_ambiente(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "uma-senha-bem-longa")
    monkeypatch.setenv("SESSION_DAYS", "30")
    monkeypatch.setenv("RENDER", "true")
    cfg = Config.from_env()
    assert cfg.auth_enabled and cfg.session_days == 30 and cfg.cookie_secure


def test_botao_de_entrar_so_funciona_depois_do_script_carregar(client):
    html = client.get("/login").text
    assert 'id="btn" disabled' in html
    assert 'method="post"' in html  # nunca GET: nada do formulário vai para a URL
