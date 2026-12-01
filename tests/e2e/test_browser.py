"""Testes de ponta a ponta no navegador (Playwright + servidor real).

Rodam com:  pytest -m e2e --browser chromium --browser firefox --browser webkit
(WebKit é o motor do Safari; precisa de: playwright install chromium firefox webkit)
A auditoria de acessibilidade usa o axe-core se AXE_PATH apontar para axe.min.js.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

expect = pytest.importorskip("playwright.sync_api").expect

pytestmark = pytest.mark.e2e
PASSWORD = "senha-de-teste-e2e"
SEED = """seg-sex 08:00-12:00 Trabalho
todo dia 21:00-22:00 Leitura
tarefa: Estudar para a prova | 4h | até 20/12 | alta"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = _free_port()
    env = {
        **os.environ,
        "DB_PATH": str(tmp_path_factory.mktemp("db") / "e2e.db"),
        "DATABASE_URL": "",
        "APP_PASSWORD": PASSWORD,
        "SECRET_KEY": "e2e-secret",
        "WHATSAPP_PROVIDER": "console",
        "SCHEDULER_ENABLED": "false",
    }
    env.pop("RENDER", None)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(base + "/healthz").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("servidor não subiu")
    yield base
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page_errors():
    return []


def _watch(page, errors):
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e} {e.stack}"))
    page.on("console", lambda m: m.type == "error" and "401" not in m.text and errors.append(m.text))


def _login(page, base):
    page.goto(base + "/login")
    page.fill("#pw", PASSWORD)
    page.click("#btn")
    page.wait_for_url(base + "/")


def test_fluxo_principal_e_sessao_persistente(server, browser, page_errors):
    ctx = browser.new_context(locale="pt-BR", viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    _watch(page, page_errors)

    page.goto(server + "/")
    assert page.url.endswith("/login")
    page.fill("#pw", "errada")
    page.click("#btn")
    # espera a animação abrir a caixa (no Safari o texto só "aparece" depois dela)
    expect(page.locator("#errMsg")).to_contain_text("incorreta")
    _login(page, server)

    page.click(".bnav button[data-tab=add]")
    page.fill("#bulk", SEED)
    page.click("#imp")
    page.wait_for_selector("#impRes .pill")
    assert "1 tarefas" in page.inner_text("#impRes") or "1 tarefa" in page.inner_text("#impRes")

    page.click(".bnav button[data-tab=mes]")
    page.wait_for_selector(".cell.today")
    page.click(".cell.today")
    page.wait_for_selector("#tab-dia:not(.hide)")

    # sessão sobrevive a fechar e abrir o navegador
    storage = ctx.storage_state()
    ctx.close()
    ctx2 = browser.new_context(storage_state=storage, locale="pt-BR")
    page2 = ctx2.new_page()
    _watch(page2, page_errors)
    page2.goto(server + "/login")
    page2.wait_for_url(server + "/")
    ctx2.close()
    assert page_errors == []


def test_concluir_tarefa(server, browser, page_errors):
    ctx = browser.new_context(locale="pt-BR")
    page = ctx.new_page()
    _watch(page, page_errors)
    _login(page, server)
    page.evaluate(
        """async (seed) => { await fetch('/api/import', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({text: seed, replace: true})}) }""",
        SEED,
    )
    plan = page.evaluate("async () => (await fetch('/api/plan?start=2000-01-01&end=2100-01-01')).json()")
    task_day = next(p["date"] for p in plan if p["kind"] == "tarefa")
    page.goto(server + "/")
    page.wait_for_load_state("networkidle")  # deixa a carga inicial terminar antes de trocar o dia
    page.evaluate(f"() => {{ state.day = '{task_day}'; return renderDay(); }}")
    page.locator(".chk").first.check()  # localizador: sobrevive a redesenhos da tela
    page.wait_for_selector(".blk.tarefa.done")
    ctx.close()
    assert page_errors == []


def test_usa_o_fuso_do_servidor_mesmo_com_o_aparelho_em_outro_fuso(server, browser):
    ctx = browser.new_context(locale="pt-BR", timezone_id="Asia/Tokyo")  # +12h em relação a Palmas
    page = ctx.new_page()
    _login(page, server)
    server_date = (
        httpx.get(server + "/healthz") and page.evaluate("async () => (await fetch('/api/now')).json()")["date"]
    )
    assert page.evaluate("() => clock.today()") == server_date
    ctx.close()


def test_acessibilidade_axe(server, browser):
    axe = os.getenv("AXE_PATH")
    if not axe or not Path(axe).exists():
        pytest.skip("defina AXE_PATH para rodar a auditoria (npm i axe-core)")
    script = Path(axe).read_text()
    ctx = browser.new_context(locale="pt-BR", bypass_csp=True, reduced_motion="reduce")
    page = ctx.new_page()
    page.goto(server + "/login")
    violations = {}
    for tab in (None, "dia", "mes", "add", "cfg"):
        if tab:
            if page.url.endswith("/login"):
                _login(page, server)
            page.click(f".seg button[data-tab={tab}]")
            page.wait_for_timeout(400)
        page.add_script_tag(content=script)
        found = page.evaluate(
            "async () => (await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa']}})).violations.map(v => v.id)"
        )
        if found:
            violations[tab or "login"] = found
    ctx.close()
    assert violations == {}


def _phone(playwright, browser_name, name="iPhone 13"):
    device = dict(playwright.devices[name])
    device.pop("default_browser_type", None)
    if browser_name == "firefox":
        device.pop("is_mobile", None)  # o Firefox não emula celular; usa só o tamanho da tela
    return device


def test_celular_sem_zoom_nos_campos_e_sem_rolagem_lateral(server, browser, browser_name, playwright, page_errors):
    ctx = browser.new_context(**_phone(playwright, browser_name), locale="pt-BR")
    page = ctx.new_page()
    _watch(page, page_errors)
    page.goto(server + "/login")
    assert page.evaluate("() => parseFloat(getComputedStyle(document.querySelector('#pw')).fontSize)") >= 16
    _login(page, server)
    assert page.is_visible(".bnav")
    for tab in ("dia", "mes", "add", "cfg"):
        page.click(f".bnav button[data-tab={tab}]")
        page.wait_for_timeout(300)
        assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"), tab
        # o Safari do iPhone dá zoom ao tocar em campos com fonte menor que 16px
        small = page.evaluate(
            """() => [...document.querySelectorAll('input:not([type=checkbox]), textarea')]
              .filter((el) => el.offsetParent && parseFloat(getComputedStyle(el).fontSize) < 16)
              .map((el) => el.id || el.name)"""
        )
        assert small == [], f"{tab}: {small}"
    ctx.close()
    assert page_errors == []


def test_sem_internet_mostra_aviso_claro(server, browser, page_errors):
    ctx = browser.new_context(locale="pt-BR")
    page = ctx.new_page()
    _watch(page, page_errors)
    _login(page, server)
    page.wait_for_load_state("networkidle")
    ctx.set_offline(True)
    page.click(".seg button[data-tab=mes]")
    expect(page.locator("#toast")).to_contain_text("Sem conexão")
    ctx.set_offline(False)
    ctx.close()
    assert [e for e in page_errors if "Failed to load resource" not in e] == []


def test_icones_do_iphone_e_do_android(server, browser):
    ctx = browser.new_context()
    page = ctx.new_page()
    page.goto(server + "/login")
    href = page.get_attribute("link[rel=apple-touch-icon]", "href")
    assert href.endswith(".png")  # o Safari ignora apple-touch-icon em SVG
    r = page.request.get(server + href)
    assert r.ok and r.headers["content-type"] == "image/png"
    ctx.close()
