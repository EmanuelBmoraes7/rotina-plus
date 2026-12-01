"""Envio de mensagens de WhatsApp.

Todos os provedores seguem o protocolo `Notifier` (um método `send`), então trocar de
provedor é só mudar `WHATSAPP_PROVIDER` — o resto do app não sabe qual está em uso.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol

import httpx

if TYPE_CHECKING:
    from ..config import Config

log = logging.getLogger(__name__)


class Notifier(Protocol):
    def send(self, text: str) -> bool: ...


class ConsoleNotifier:
    """Só imprime no terminal — para desenvolvimento e testes."""

    def send(self, text: str) -> bool:
        print(f"\n📲 [WHATSAPP SIMULADO]\n{text}\n", flush=True)
        return True


class CallMeBotNotifier:
    """Grátis, uso pessoal: manda mensagem para o próprio número que ativou o bot.
    Ativação: salvar +34 684 783 708 e enviar 'I allow callmebot to send me messages'."""

    URL = "https://api.callmebot.com/whatsapp.php"

    def __init__(self, phone: str, apikey: str):
        self.phone, self.apikey = phone, apikey

    def send(self, text: str) -> bool:
        try:
            r = httpx.get(self.URL, params={"phone": self.phone, "text": text, "apikey": self.apikey}, timeout=20)
        except httpx.HTTPError as e:
            log.error("CallMeBot erro de rede: %s", e)
            return False
        ok = r.status_code == 200 and "error" not in r.text.lower()
        if not ok:
            log.error("CallMeBot falhou: %s %s", r.status_code, r.text[:300])
        return ok


class TwilioNotifier:
    """Twilio WhatsApp (sandbox ou número aprovado)."""

    def __init__(self, sid: str, token: str, from_: str, to: str):
        self.sid, self.token, self.from_, self.to = sid, token, from_, to

    def send(self, text: str) -> bool:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Messages.json"
        try:
            r = httpx.post(
                url, auth=(self.sid, self.token), data={"From": self.from_, "To": self.to, "Body": text}, timeout=20
            )
        except httpx.HTTPError as e:
            log.error("Twilio erro de rede: %s", e)
            return False
        if r.status_code >= 300:
            log.error("Twilio falhou: %s %s", r.status_code, r.text[:300])
        return r.status_code < 300


def build_notifier(cfg: Config) -> Notifier:
    provider = cfg.whatsapp_provider
    if provider == "callmebot":
        return CallMeBotNotifier(cfg.callmebot_phone, cfg.callmebot_apikey)
    if provider == "twilio":
        return TwilioNotifier(cfg.twilio_sid, cfg.twilio_token, cfg.twilio_from, cfg.twilio_to)
    return ConsoleNotifier()
