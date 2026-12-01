"""Testes de propriedade: o planejador deve respeitar as regras para QUALQUER entrada válida.

O Hypothesis gera centenas de combinações de rotinas, eventos e tarefas aleatórias e procura
um contraexemplo. Se achar, ele reduz ao menor caso possível e mostra no erro.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.core.models import Event, Routine, Settings, Task
from app.core.planner import generate_plan
from app.core.timeutil import to_min

TZ = ZoneInfo("America/Araguaina")
START = datetime(2026, 12, 1, 6, 0, tzinfo=TZ)
HORIZON = 21

hm = st.integers(min_value=0, max_value=23 * 12 - 1).map(lambda i: f"{i * 5 // 60:02d}:{i * 5 % 60:02d}")


@st.composite
def interval(draw):
    s = draw(st.integers(5 * 12, 21 * 12)) * 5  # 05:00–21:00
    d = draw(st.integers(1, 36)) * 5  # 5 min – 3 h
    e = min(s + d, 23 * 60 + 55)
    return f"{s // 60:02d}:{s % 60:02d}", f"{e // 60:02d}:{e % 60:02d}"


@st.composite
def routines(draw):
    out = []
    for i in range(draw(st.integers(0, 3))):
        s, e = draw(interval())
        days = sorted(draw(st.sets(st.integers(0, 6), min_size=1, max_size=7)))
        out.append(Routine(f"Rotina {i}", s, e, ",".join(map(str, days)), id=i + 1))
    return out


@st.composite
def events(draw):
    out = []
    for i in range(draw(st.integers(0, 4))):
        s, e = draw(interval())
        d = START.date() + timedelta(days=draw(st.integers(0, HORIZON)))
        out.append(Event(f"Evento {i}", d.isoformat(), s, e, id=i + 1))
    return out


@st.composite
def tasks(draw):
    out = []
    for i in range(draw(st.integers(1, 4))):
        min_block = draw(st.sampled_from([15, 30, 45]))
        max_block = draw(st.integers(min_block, 120))
        deadline = START.date() + timedelta(days=draw(st.integers(0, HORIZON)))
        start_offset = draw(st.one_of(st.none(), st.integers(0, HORIZON)))
        start_date = (START.date() + timedelta(days=start_offset)).isoformat() if start_offset is not None else None
        out.append(
            Task(
                title=f"Tarefa {i}",
                total_minutes=draw(st.integers(15, 900)),
                deadline=deadline.isoformat(),
                priority=draw(st.integers(1, 3)),
                min_block=min_block,
                max_block=max_block,
                max_per_day=draw(st.integers(max_block, 300)),
                preferred=draw(st.sampled_from(["qualquer", "manha", "tarde", "noite"])),
                start_date=start_date,
                id=i + 1,
            )
        )
    return out


@st.composite
def user_settings(draw):
    ds = draw(st.integers(5, 9)) * 60
    de = draw(st.integers(18, 23)) * 60
    return Settings(
        day_start=f"{ds // 60:02d}:00",
        day_end=f"{de // 60:02d}:00",
        buffer_min=draw(st.sampled_from([0, 5, 10, 15])),
        max_focus_per_day=draw(st.integers(30, 600)),
        spread=draw(st.booleans()),
    )


def _plan(evs, rots, tks, cfg):
    return generate_plan(START, START.date() + timedelta(days=HORIZON), evs, rots, tks, cfg)


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(events(), routines(), tasks(), user_settings())
def test_regras_que_nunca_podem_falhar(evs, rots, tks, cfg):
    items, warnings = _plan(evs, rots, tks, cfg)
    by_task = {t.id: t for t in tks}
    task_items = [i for i in items if i.kind == "tarefa"]

    # 1. blocos de tarefa nunca se sobrepõem entre si nem a compromissos/rotinas
    for day in {i.date for i in items}:
        blocks = sorted(
            ((to_min(i.start), to_min(i.end), i) for i in items if i.date == day and i.kind != "pausa"),
            key=lambda b: (b[0], b[1]),
        )
        for a, b in zip(blocks, blocks[1:], strict=False):
            if a[2].kind == "tarefa" or b[2].kind == "tarefa":
                assert a[1] <= b[0], f"sobreposição em {day}: {a[2]} x {b[2]}"

    for it in task_items:
        t = by_task[it.ref_id]
        s, e = to_min(it.start), to_min(it.end)
        # 2. dentro do horário do dia, com duração positiva
        assert to_min(cfg.day_start) <= s < e <= to_min(cfg.day_end)
        # 3. nunca depois do prazo nem antes do "a partir de"
        assert it.date <= t.deadline
        assert not t.start_date or it.date >= t.start_date
        # 4. bloco nunca maior que o máximo
        assert e - s <= t.max_block

    for t in tks:
        done = sum(to_min(i.end) - to_min(i.start) for i in task_items if i.ref_id == t.id)
        # 5. nunca agenda mais do que a tarefa precisa
        assert done <= t.total_minutes
        # 6. se faltou tempo, o usuário é avisado
        if done < t.total_minutes:
            assert any(t.title in w for w in warnings), f"faltou {t.title} sem aviso"

    # 7. foco diário respeitado
    for day in {i.date for i in task_items}:
        used = sum(to_min(i.end) - to_min(i.start) for i in task_items if i.date == day)
        assert used <= cfg.max_focus_per_day


@settings(max_examples=100, deadline=None)
@given(events(), routines(), tasks(), user_settings())
def test_deterministico(evs, rots, tks, cfg):
    """Mesma entrada → mesmo plano (o app pode regerar sem embaralhar a agenda)."""
    assert _plan(evs, rots, tks, cfg) == _plan(evs, rots, tks, cfg)


@settings(max_examples=100, deadline=None)
@given(tasks(), user_settings())
def test_folga_livre_e_suficiente_agenda_tudo(tks, cfg):
    """Sem compromissos e com prazo longo, toda tarefa pequena deve caber."""
    small = [
        Task(t.title, min(t.total_minutes, 60), (START.date() + timedelta(days=HORIZON)).isoformat(), id=t.id)
        for t in tks
    ]
    roomy = Settings(
        day_start="07:00", day_end="22:00", buffer_min=0, max_focus_per_day=600, lunch_start="", lunch_end=""
    )
    items, warnings = _plan([], [], small, roomy)
    assert warnings == []
    for t in small:
        assert sum(to_min(i.end) - to_min(i.start) for i in items if i.ref_id == t.id) == t.total_minutes


def test_inicio_no_meio_do_dia_nao_agenda_no_passado():
    now = datetime(2026, 12, 1, 15, 7, tzinfo=TZ)
    items, _ = generate_plan(now, date(2026, 12, 1), [], [], [Task("X", 120, "2026-12-03", id=1)], Settings())
    first_today = [i for i in items if i.date == "2026-12-01"]
    assert all(to_min(i.start) >= 15 * 60 + 7 for i in first_today)
