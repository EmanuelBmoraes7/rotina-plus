"""Regressões dos bugs encontrados na revisão de código (cada teste falhava antes da correção)."""

import asyncio
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.alerts import due_alerts
from app.core.ics import build_ics
from app.core.models import Event, PlanItem, Routine, Settings, Task
from app.core.parser import parse_text
from app.core.planner import generate_plan
from app.core.timeutil import span, to_hm, to_min, window
from app.infra import db
from app.scheduler import AlertScheduler

TZ = ZoneInfo("America/Araguaina")
NOON = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)  # terça


# ---------- meia-noite ----------
def test_timeutil_entende_24h():
    assert to_min("24:00") == 1440 and to_hm(1440) == "24:00"
    assert span("22:00", "24:00") == 120
    s, e = window("2026-12-01", "22:00", "24:00", TZ)
    assert (e - s).total_seconds() == 2 * 3600
    with pytest.raises(ValueError):
        to_min("25:00")


def test_rotina_ate_meia_noite_nao_cria_bloco_fantasma_de_24h():
    r = Routine("Jogo", "22:00", "00:00", "0,1,2,3,4,5,6", id=1)
    items, _ = generate_plan(NOON, date(2026, 12, 3), [], [r], [], Settings())
    jogos = [i for i in items if i.title == "Jogo"]
    assert all(i.start != i.end for i in jogos)
    assert {(i.start, i.end) for i in jogos} == {("22:00", "24:00")}


def test_bloco_ate_meia_noite_dura_o_tempo_certo():
    r = Routine("Leitura", "23:00", "00:00", "1", id=1)
    items, _ = generate_plan(NOON, date(2026, 12, 1), [], [r], [], Settings())
    (it,) = [i for i in items if i.title == "Leitura"]
    assert it.end == "24:00" and span(it.start, it.end) == 60


def test_evento_que_atravessa_meia_noite_ocupa_o_dia_seguinte():
    ev = Event("Festa", "2026-12-01", "23:00", "02:00", id=1)
    items, _ = generate_plan(NOON, date(2026, 12, 2), [ev], [], [], Settings(day_start="00:00", day_end="23:00"))
    festa = sorted((i.date, i.start, i.end) for i in items if i.title == "Festa")
    assert festa == [("2026-12-01", "23:00", "24:00"), ("2026-12-02", "00:00", "02:00")]


def test_atividade_continua_apos_meia_noite_nao_gera_avisos_falsos():
    items = [
        PlanItem("2026-12-01", "22:00", "24:00", "Plantão", "rotina", 1),
        PlanItem("2026-12-02", "00:00", "02:00", "Plantão", "rotina", 1),
    ]
    st = Settings()
    at_midnight = due_alerts(items, st, datetime(2026, 12, 2, 0, 0, tzinfo=TZ), set())
    assert at_midnight == []  # nem "Fim" às 24:00 nem "Agora" às 00:00
    before_real_end = due_alerts(items, st, datetime(2026, 12, 2, 1, 40, tzinfo=TZ), set())
    assert [a.key.split("|")[-1] for a in before_real_end] == ["before:20"]


def test_ics_com_fim_24h():
    out = build_ics([PlanItem("2026-12-01", "22:00", "24:00", "Leitura", "rotina", 1)], TZ, [20])
    assert "DTSTART:20261202T010000Z" in out and "DTEND:20261202T030000Z" in out


# ---------- blocos já feitos ----------
def test_bloco_feito_continua_ocupando_o_horario_e_conta_no_dia():
    task = Task("Estudar", 240, "2026-12-01", max_block=60, max_per_day=240, id=1)
    kept = [PlanItem("2026-12-01", "09:00", "10:00", "Estudar", "tarefa", 1, done=True)]
    st = Settings(day_start="10:30", max_focus_per_day=120)
    items, _ = generate_plan(NOON, date(2026, 12, 1), [], [], [task], st, {1: 60}, kept)
    novos = [i for i in items if i.kind == "tarefa"]
    assert all(not (to_min(i.start) < 600 and to_min(i.end) > 540) for i in novos), "sobrepôs o bloco feito"
    assert sum(span(i.start, i.end) for i in novos) == 60  # 120 de foco − 60 já feitos hoje


# ---------- prioridade × prazo ----------
def test_tarefa_urgente_passa_na_frente_de_prioridade_alta_distante():
    st = Settings(day_start="08:00", day_end="09:00", lunch_start="", lunch_end="", spread=False, buffer_min=0)
    urgente = Task("Urgente", 60, "2026-12-01", priority=2, id=1)
    importante = Task("Importante", 60, "2026-12-20", priority=3, id=2)
    early = datetime(2026, 12, 1, 6, 0, tzinfo=TZ)
    items, warnings = generate_plan(early, date(2026, 12, 1), [], [], [urgente, importante], st)
    assert [i.title for i in items if i.date == "2026-12-01"] == ["Urgente"]
    assert [w for w in warnings if "Urgente" in w] == []


# ---------- parser ----------
@pytest.mark.parametrize("line", ["segredo 08:00-09:00 X", "terminal 08:00-09:00 X", "segunda sexta 08:00-09:00 X"])
def test_parser_nao_aceita_palavras_que_so_parecem_dias(line):
    r = parse_text(line, date(2026, 12, 1))
    assert r["routines"] == [] and len(r["errors"]) == 1


def test_parser_aceita_nomes_completos_dos_dias():
    r = parse_text("segunda a sexta 08:00-09:00 Trabalho\nsábado e domingo 10:00-11:00 Feira", date(2026, 12, 1))
    assert [x.days for x in r["routines"]] == ["0,1,2,3,4", "5,6"]


def test_parser_rejeita_evento_com_fim_antes_do_inicio():
    r = parse_text("10/12 14:00-09:00 Prova", date(2026, 12, 1))
    assert r["events"] == [] and "fim" in r["errors"][0].lower()


def test_parser_aceita_evento_ate_meia_noite():
    r = parse_text("10/12 22:00-00:00 Festa", date(2026, 12, 1))
    assert r["events"][0].end == "00:00"


def test_parser_a_partir_de_no_mesmo_ano_do_prazo():
    r = parse_text("tarefa: A | 2h | até 20/12 | a partir de 01/12", date(2026, 12, 15))
    (t,) = r["tasks"]
    assert (t.start_date, t.deadline) == ("2026-12-01", "2026-12-20")


def test_parser_titulo_longo_e_data_invalida():
    r = parse_text("10/12 10:00-11:00 " + "x" * 300 + "\n31/02 10:00-11:00 Y", date(2026, 12, 1))
    assert r["events"] == [] and len(r["errors"]) == 2
    assert "data inválida" in r["errors"][1]


# ---------- agendador ----------
class Spy:
    def __init__(self):
        self.sent = []

    def send(self, text):
        self.sent.append(text)
        return True


@pytest.fixture
def scheduler(make_config):
    cfg = make_config()
    db.configure(cfg.database_url, cfg.db_path)
    db.reset()
    return AlertScheduler(cfg, Spy())


def test_falha_ao_gravar_no_banco_nao_duplica_aviso(scheduler, monkeypatch):
    db.replace_future_plan("2026-11-30", "00:00", [PlanItem("2026-12-01", "14:00", "15:00", "Estudar", "tarefa", 1)])

    def boom(_key):
        raise RuntimeError("banco hibernando")

    monkeypatch.setattr(db, "mark_sent", boom)
    at = datetime(2026, 12, 1, 14, 41, tzinfo=TZ)
    asyncio.run(scheduler.tick(at))
    asyncio.run(scheduler.tick(at))
    assert len(scheduler.notifier.sent) == 1


def test_erro_em_um_aviso_nao_bloqueia_os_outros(scheduler):
    db.replace_future_plan(
        "2026-11-30",
        "00:00",
        [
            PlanItem("2026-12-01", "14:00", "15:00", "A", "tarefa", 1),
            PlanItem("2026-12-01", "14:00", "15:00", "B", "tarefa", 2),
        ],
    )
    calls = []

    def flaky(text):
        calls.append(text)
        if len(calls) == 1:
            raise RuntimeError("rede caiu")
        return True

    scheduler.notifier.send = flaky
    asyncio.run(scheduler.tick(datetime(2026, 12, 1, 14, 0, tzinfo=TZ)))
    assert len(calls) == 2


def test_invalidacao_durante_recarga_nao_se_perde(scheduler, monkeypatch):
    real = db.sent_keys

    def sent_keys_with_concurrent_write():
        scheduler.invalidate()  # outra requisição gravou enquanto o cache recarregava
        return real()

    monkeypatch.setattr(db, "sent_keys", sent_keys_with_concurrent_write)
    scheduler.cache.ensure_fresh(datetime(2026, 12, 1, 9, 0, tzinfo=TZ))
    assert scheduler.cache.dirty is True
