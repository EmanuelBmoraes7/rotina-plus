from dataclasses import replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.alerts import due_alerts
from app.core.ics import build_ics
from app.core.models import PlanItem, Settings
from app.core.parser import parse_text

TZ = ZoneInfo("America/Araguaina")
HOJE = date(2026, 11, 30)


def test_parser_todos_os_formatos():
    txt = """
# comentário
seg-sex 08:00-14:00 Estágio ATI
seg,qua,sex 19h-22h30 Faculdade
todo dia 06:30 às 07:15 Academia
fim de semana 09:00-10:00 Inglês
10/12 19:00-21:00 Prova de Redes
15/01 14h-15h30 Dentista
tarefa: Estudar Redes | 10h | até 09/12 | alta
tarefa: POO | 6h30 | até 20/12 | noite | a partir de 02/12
linha estranha
"""
    r = parse_text(txt, HOJE)
    assert [x.days for x in r["routines"]] == ["0,1,2,3,4", "0,2,4", "0,1,2,3,4,5,6", "5,6"]
    assert r["routines"][1].end == "22:30"
    assert r["events"][0].date == "2026-12-10"
    assert r["events"][1].date == "2027-01-15"  # mês já passou → ano seguinte
    t1, t2 = r["tasks"]
    assert (t1.total_minutes, t1.deadline, t1.priority) == (600, "2026-12-09", 3)
    assert (t2.total_minutes, t2.preferred, t2.start_date) == (390, "noite", "2026-12-02")
    assert len(r["errors"]) == 1 and "linha estranha" in r["errors"][0]


def test_tarefa_sem_prazo_da_erro():
    r = parse_text("tarefa: X | 2h", HOJE)
    assert r["tasks"] == [] and "prazo" in r["errors"][0]


def _items():
    return [
        PlanItem("2026-11-30", "14:00", "15:00", "Estudar", "tarefa", 1, id=1),
        PlanItem("2026-11-30", "15:10", "16:00", "POO", "tarefa", 2, id=2),
    ]


def test_alerta_20_min_antes():
    now = datetime(2026, 11, 30, 14, 41, tzinfo=TZ)
    due = due_alerts(_items(), Settings(), now, set())
    assert [a.key.split("|")[-1] for a in due] == ["before:20"]
    assert "Faltam 20 min" in due[0].message


def test_alerta_fim_mostra_proxima():
    now = datetime(2026, 11, 30, 15, 0, tzinfo=TZ)
    due = due_alerts(_items(), Settings(), now, set())
    assert "Próxima: *POO* às 15:10" in due[-1].message


def test_nao_repete_e_ignora_feito():
    now = datetime(2026, 11, 30, 14, 41, tzinfo=TZ)
    sent = {a.key for a in due_alerts(_items(), Settings(), now, set())}
    assert due_alerts(_items(), Settings(), now, sent) == []
    feitos = [replace(i, done=True) for i in _items()]
    assert due_alerts(feitos, Settings(), now, set()) == []


def test_ics():
    out = build_ics(_items(), TZ, [20, 5])
    assert out.startswith("BEGIN:VCALENDAR") and out.count("BEGIN:VEVENT") == 2
    assert "DTSTART:20261130T170000Z" in out  # 14:00 em Palmas = 17:00 UTC
    assert "TRIGGER;RELATED=END:-PT20M" in out
