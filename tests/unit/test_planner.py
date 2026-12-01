from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.models import Event, Routine, Settings, Task
from app.core.planner import generate_plan, subtract
from app.core.timeutil import to_min

TZ = ZoneInfo("America/Araguaina")
SEG = datetime(2026, 11, 30, 6, 0, tzinfo=TZ)  # segunda, 06:00


def mins(items, kind="tarefa", ref=None):
    return sum(to_min(i.end) - to_min(i.start) for i in items if i.kind == kind and (ref is None or i.ref_id == ref))


def no_overlap(items):
    by = {}
    for i in items:
        by.setdefault(i.date, []).append((to_min(i.start), to_min(i.end), i))
    for lst in by.values():
        lst.sort(key=lambda x: x[0])
        for (_s1, e1, a), (s2, _e2, b) in zip(lst, lst[1:], strict=False):
            if a.kind == "tarefa" or b.kind == "tarefa":
                assert e1 <= s2, f"sobreposição: {a} x {b}"


def test_subtract():
    assert subtract([(0, 100)], [(10, 20), (50, 60)]) == [(0, 10), (20, 50), (60, 100)]


def test_tarefa_inteira_encaixada_sem_sobrepor():
    routines = [
        Routine("Estágio", "08:00", "14:00", "0,1,2,3,4", id=1),
        Routine("Faculdade", "19:00", "22:00", "0,2,4", id=2),
    ]
    events = [Event("Prova", "2026-12-02", "15:00", "17:00", id=1)]
    tasks = [Task("Estudar Redes", 600, "2026-12-05", priority=3, id=1), Task("POO", 240, "2026-12-10", id=2)]
    items, warn = generate_plan(SEG, date(2026, 12, 31), events, routines, tasks, Settings())
    assert mins(items, ref=1) == 600
    assert mins(items, ref=2) == 240
    assert warn == []
    no_overlap(items)


def test_respeita_prazo_e_inicio():
    tasks = [Task("Artigo", 120, "2026-12-03", start_date="2026-12-02", id=1)]
    items, _ = generate_plan(SEG, date(2026, 12, 31), [], [], tasks, Settings())
    datas = {i.date for i in items if i.kind == "tarefa"}
    assert datas <= {"2026-12-02", "2026-12-03"}


def test_limite_de_foco_diario():
    st = Settings(max_focus_per_day=120)
    tasks = [Task("A", 600, "2026-12-31", max_per_day=600, max_block=600, id=1)]
    items, _ = generate_plan(SEG, date(2026, 12, 31), [], [], tasks, st)
    por_dia = {}
    for i in items:
        if i.kind == "tarefa":
            por_dia[i.date] = por_dia.get(i.date, 0) + to_min(i.end) - to_min(i.start)
    assert max(por_dia.values()) <= 120


def test_distribui_ate_o_prazo():
    tasks = [Task("Longa", 600, "2026-12-20", id=1)]
    items, warn = generate_plan(SEG, date(2026, 12, 31), [], [], tasks, Settings())
    dias = sorted({i.date for i in items if i.kind == "tarefa"})
    assert mins(items, ref=1) == 600 and not warn
    assert len(dias) >= 15 and dias[-1] <= "2026-12-20"


def test_modo_adiantar():
    tasks = [Task("Longa", 600, "2026-12-20", id=1)]
    items, _ = generate_plan(SEG, date(2026, 12, 31), [], [], tasks, Settings(spread=False))
    assert len({i.date for i in items if i.kind == "tarefa"}) == 5  # 120 min/dia


def test_avisa_quando_nao_cabe():
    st = Settings(day_start="08:00", day_end="09:00", lunch_start="", lunch_end="")
    tasks = [Task("Enorme", 600, "2026-11-30", id=1)]
    _, warn = generate_plan(SEG, date(2026, 11, 30), [], [], tasks, st)
    assert warn and "Enorme" in warn[0]


def test_preferencia_noite():
    st = Settings(day_end="23:00")
    tasks = [Task("Noturna", 60, "2026-12-02", preferred="noite", id=1), Task("Qualquer", 60, "2026-12-02", id=2)]
    items, _ = generate_plan(SEG, date(2026, 12, 2), [], [], tasks, st)
    noturna = next(i for i in items if i.ref_id == 1)
    assert to_min(noturna.start) >= 18 * 60


def test_comeca_depois_de_agora():
    agora = datetime(2026, 11, 30, 15, 7, tzinfo=TZ)
    tasks = [Task("X", 60, "2026-11-30", id=1)]
    items, _ = generate_plan(agora, date(2026, 11, 30), [], [], tasks, Settings())
    assert to_min(items[0].start) >= 15 * 60 + 10


def test_minutos_ja_feitos_sao_descontados():
    tasks = [Task("X", 120, "2026-12-31", id=1)]
    items, _ = generate_plan(SEG, date(2026, 12, 31), [], [], tasks, Settings(), {1: 90})
    assert mins(items, ref=1) == 30


def test_rotina_que_passa_da_meia_noite():
    r = [Routine("Plantão", "22:00", "02:00", "0", id=1)]
    items, _ = generate_plan(SEG, date(2026, 12, 1), [], r, [], Settings())
    rot = [(i.date, i.start, i.end) for i in items if i.kind == "rotina"]
    assert ("2026-11-30", "22:00", "24:00") in rot and ("2026-12-01", "00:00", "02:00") in rot
