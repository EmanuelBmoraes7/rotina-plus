"""Integração opcional com o Google Agenda.

Configurar uma vez:
  1. Google Cloud Console → crie um projeto → ative a "Google Calendar API".
  2. Tela de consentimento OAuth (tipo Externo, adicione seu e-mail como usuário de teste).
  3. Credenciais → ID do cliente OAuth → "App para computador" → baixe como credentials.json
     e coloque na raiz do projeto.
  4. Rode:  python -m app.infra.gcal auth   (abre o navegador; gera data/google_token.json)

Depois disso, o botão "Google Agenda" na tela envia a rotina (e pode importar seus eventos).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, time, timedelta

from ..core.alerts import item_window
from ..core.models import Event, PlanItem

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
TAG = "rotinaPlus"
COLORS = {"evento": "11", "rotina": "9", "tarefa": "10", "pausa": "8"}  # vermelho, azul, verde, cinza


def _token():
    return os.getenv("GOOGLE_TOKEN", "data/google_token.json")


def _creds_file():
    return os.getenv("GOOGLE_CREDENTIALS", "credentials.json")


def get_service(interactive: bool = False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = None
    if os.path.exists(_token()):
        creds = Credentials.from_authorized_user_file(_token(), SCOPES)
    elif os.getenv("GOOGLE_TOKEN_JSON"):  # produção: conteúdo do token gerado localmente
        creds = Credentials.from_authorized_user_info(json.loads(os.environ["GOOGLE_TOKEN_JSON"]), SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError("Google Agenda não autorizado. Rode no terminal: python -m app.infra.gcal auth")
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds = InstalledAppFlow.from_client_secrets_file(_creds_file(), SCOPES).run_local_server(port=0)
    try:
        os.makedirs(os.path.dirname(_token()) or ".", exist_ok=True)
        with open(_token(), "w") as f:
            f.write(creds.to_json())
    except OSError:
        pass  # disco somente-leitura/efêmero: o token continua valendo via GOOGLE_TOKEN_JSON
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _range(start: date, end: date, tz):
    return (
        datetime.combine(start, time.min, tzinfo=tz).isoformat(),
        datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz).isoformat(),
    )


def push_plan(
    service, items: list[PlanItem], tz, start: date, end: date, reminder_min: int = 10, calendar_id: str = "primary"
) -> dict:
    """Apaga os eventos que o app criou antes nesse intervalo e envia o plano atual."""
    tmin, tmax = _range(start, end, tz)
    removed = 0
    page = None
    while True:
        res = (
            service.events()
            .list(
                calendarId=calendar_id,
                privateExtendedProperty=f"{TAG}=1",
                timeMin=tmin,
                timeMax=tmax,
                singleEvents=True,
                maxResults=2500,
                pageToken=page,
            )
            .execute()
        )
        for ev in res.get("items", []):
            service.events().delete(calendarId=calendar_id, eventId=ev["id"]).execute()
            removed += 1
        page = res.get("nextPageToken")
        if not page:
            break
    created = 0
    for it in items:
        if it.kind == "pausa":
            continue
        s, e = item_window(it, tz)
        body = {
            "summary": it.title,
            "description": f"[{it.kind}] Gerado pelo Rotina+",
            "start": {"dateTime": s.isoformat(), "timeZone": str(tz)},
            "end": {"dateTime": e.isoformat(), "timeZone": str(tz)},
            "colorId": COLORS.get(it.kind, "1"),
            "extendedProperties": {"private": {TAG: "1"}},
            "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": reminder_min}]},
        }
        service.events().insert(calendarId=calendar_id, body=body).execute()
        created += 1
    return {"removed": removed, "created": created}


def pull_events(service, tz, start: date, end: date, calendar_id: str = "primary") -> list[Event]:
    """Lê seus compromissos do Google Agenda (ignora os que o próprio app criou)."""
    tmin, tmax = _range(start, end, tz)
    out, page = [], None
    while True:
        res = (
            service.events()
            .list(
                calendarId=calendar_id,
                timeMin=tmin,
                timeMax=tmax,
                singleEvents=True,
                orderBy="startTime",
                maxResults=2500,
                pageToken=page,
            )
            .execute()
        )
        for ev in res.get("items", []):
            if ev.get("extendedProperties", {}).get("private", {}).get(TAG):
                continue
            s, e = ev.get("start", {}).get("dateTime"), ev.get("end", {}).get("dateTime")
            if not s or not e:  # evento de dia inteiro — ignora
                continue
            ds = datetime.fromisoformat(s).astimezone(tz)
            de = datetime.fromisoformat(e).astimezone(tz)
            out.append(
                Event(
                    title=ev.get("summary", "(sem título)"),
                    date=ds.date().isoformat(),
                    start=ds.strftime("%H:%M"),
                    end=de.strftime("%H:%M"),
                    category="google",
                    notes=ev["id"],
                )
            )
        page = res.get("nextPageToken")
        if not page:
            break
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["auth"]:
        get_service(interactive=True)
        print("✅ Google Agenda autorizado. Token salvo em", _token())
        print("   Para produção, copie o conteúdo desse arquivo para a variável GOOGLE_TOKEN_JSON.")
    else:
        print("Uso: python -m app.infra.gcal auth")
