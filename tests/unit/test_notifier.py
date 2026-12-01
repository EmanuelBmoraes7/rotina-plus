"""Provedores de WhatsApp, sem rede (httpx é substituído)."""

import httpx
import pytest

from app.infra import notifier as n


class Resp:
    def __init__(self, status=200, text="Message queued"):
        self.status_code, self.text = status, text


def test_build_notifier_escolhe_o_provedor(make_config):
    assert isinstance(n.build_notifier(make_config(whatsapp_provider="console")), n.ConsoleNotifier)
    cmb = n.build_notifier(make_config(whatsapp_provider="callmebot", callmebot_phone="+55", callmebot_apikey="k"))
    assert isinstance(cmb, n.CallMeBotNotifier) and cmb.phone == "+55"
    tw = n.build_notifier(
        make_config(whatsapp_provider="twilio", twilio_sid="AC1", twilio_token="t", twilio_from="a", twilio_to="b")
    )
    assert isinstance(tw, n.TwilioNotifier) and tw.sid == "AC1"


def test_console_imprime(capsys):
    assert n.ConsoleNotifier().send("oi") is True
    assert "oi" in capsys.readouterr().out


def test_callmebot_sucesso_e_parametros(monkeypatch):
    calls = {}

    def fake_get(url, params, timeout):
        calls.update(url=url, params=params, timeout=timeout)
        return Resp()

    monkeypatch.setattr(n.httpx, "get", fake_get)
    assert n.CallMeBotNotifier("+5563", "KEY").send("Faltam 20 min") is True
    assert calls["params"] == {"phone": "+5563", "text": "Faltam 20 min", "apikey": "KEY"}


@pytest.mark.parametrize("resp", [Resp(500, "fail"), Resp(200, "APIKey is invalid. Error")])
def test_callmebot_falha_do_provedor(monkeypatch, resp, caplog):
    monkeypatch.setattr(n.httpx, "get", lambda *a, **k: resp)
    assert n.CallMeBotNotifier("+55", "K").send("x") is False
    assert "CallMeBot falhou" in caplog.text


def test_callmebot_sem_rede(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("sem rede")

    monkeypatch.setattr(n.httpx, "get", boom)
    assert n.CallMeBotNotifier("+55", "K").send("x") is False


def test_twilio(monkeypatch):
    sent = {}

    def fake_post(url, auth, data, timeout):
        sent.update(url=url, auth=auth, data=data)
        return Resp(201)

    monkeypatch.setattr(n.httpx, "post", fake_post)
    tw = n.TwilioNotifier("AC1", "tok", "whatsapp:+1", "whatsapp:+55")
    assert tw.send("oi") is True
    assert sent["auth"] == ("AC1", "tok") and sent["data"]["To"] == "whatsapp:+55" and "AC1" in sent["url"]

    monkeypatch.setattr(n.httpx, "post", lambda *a, **k: Resp(401, "unauthorized"))
    assert tw.send("oi") is False

    def boom(*a, **k):
        raise httpx.ReadTimeout("lento")

    monkeypatch.setattr(n.httpx, "post", boom)
    assert tw.send("oi") is False
