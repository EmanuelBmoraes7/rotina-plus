"""Testes de ponta a ponta no navegador (Playwright + servidor real).

Rodam com:  pytest -m e2e      (precisa de: playwright install chromium)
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
    page.on("pageerror", lambda e: errors.append(str(e)))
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
    page.wait_for_selector("#err.on")
    assert "incorreta" in page.inner_text("#errMsg")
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
    page.click(".seg button[data-tab=mes]") if page.is_visible(".seg") else page.click(".bnav button[data-tab=mes]")
    page.goto(server + "/")
    page.evaluate(f"() => {{ state.day = '{task_day}'; return renderDay(); }}")
    box = page.wait_for_selector(".chk")
    box.check()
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
