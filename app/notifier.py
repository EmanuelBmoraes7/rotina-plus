"""Envio de mensagens. Escolha o provedor pela variável WHATSAPP_PROVIDER."""
import logging
import os

import httpx

log = logging.getLogger("notifier")


class ConsoleNotifier:
    """Só imprime no terminal — útil para testar sem WhatsApp."""
    def send(self, text: str) -> bool:
        print(f"\n📲 [WHATSAPP SIMULADO]\n{text}\n", flush=True)
        return True


class CallMeBotNotifier:
    """Grátis, uso pessoal: manda mensagem para o SEU próprio WhatsApp.
    Ativação: adicione +34 684 783 708 nos contatos e envie
    'I allow callmebot to send me messages'. O bot responde com a apikey."""
    URL = "https://api.callmebot.com/whatsapp.php"

    def __init__(self):
        self.phone = os.environ["CALLMEBOT_PHONE"]      # ex: +5563999999999
        self.apikey = os.environ["CALLMEBOT_APIKEY"]

    def send(self, text: str) -> bool:
        try:
            r = httpx.get(self.URL, params={"phone": self.phone, "text": text,
                                            "apikey": self.apikey}, timeout=20)
            ok = r.status_code == 200 and "error" not in r.text.lower()
            if not ok:
                log.error("CallMeBot falhou: %s %s", r.status_code, r.text[:300])
            return ok
        except httpx.HTTPError as e:
            log.error("CallMeBot erro de rede: %s", e)
            return False


class TwilioNotifier:
    """Twilio WhatsApp (sandbox ou número aprovado)."""
    def __init__(self):
        self.sid = os.environ["TWILIO_ACCOUNT_SID"]
        self.token = os.environ["TWILIO_AUTH_TOKEN"]
        self.from_ = os.environ["TWILIO_WHATSAPP_FROM"]   # ex: whatsapp:+14155238886
        self.to = os.environ["TWILIO_WHATSAPP_TO"]        # ex: whatsapp:+5563999999999

    def send(self, text: str) -> bool:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Messages.json"
        try:
            r = httpx.post(url, auth=(self.sid, self.token),
                           data={"From": self.from_, "To": self.to, "Body": text}, timeout=20)
            if r.status_code >= 300:
                log.error("Twilio falhou: %s %s", r.status_code, r.text[:300])
            return r.status_code < 300
        except httpx.HTTPError as e:
            log.error("Twilio erro de rede: %s", e)
            return False


def get_notifier():
    provider = os.getenv("WHATSAPP_PROVIDER", "console").lower()
    return {"callmebot": CallMeBotNotifier, "twilio": TwilioNotifier}.get(provider, ConsoleNotifier)()
