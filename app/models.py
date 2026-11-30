from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class Event:
    """Compromisso fixo numa data (prova, reunião, consulta...)."""
    title: str
    date: str          # YYYY-MM-DD
    start: str         # HH:MM
    end: str           # HH:MM
    category: str = "evento"
    notes: str = ""
    id: int | None = None


@dataclass
class Routine:
    """Bloco fixo que se repete na semana (estágio, faculdade, academia...)."""
    title: str
    start: str
    end: str
    days: str = "0,1,2,3,4"   # 0=seg ... 6=dom
    active: bool = True
    id: int | None = None

    def day_list(self) -> list[int]:
        return [int(x) for x in str(self.days).split(",") if x.strip().isdigit()]


@dataclass
class Task:
    """Algo que precisa de X horas até um prazo — o app encaixa nos horários livres."""
    title: str
    total_minutes: int
    deadline: str                 # YYYY-MM-DD (inclusive)
    priority: int = 2             # 1 baixa, 2 média, 3 alta
    min_block: int = 30
    max_block: int = 90
    max_per_day: int = 120
    preferred: str = "qualquer"   # manha | tarde | noite | qualquer
    start_date: str | None = None
    id: int | None = None


@dataclass
class Settings:
    day_start: str = "07:00"
    day_end: str = "22:00"
    buffer_min: int = 10            # intervalo entre blocos
    max_focus_per_day: int = 240    # máx. de minutos de tarefas por dia
    lunch_start: str = "12:00"
    lunch_end: str = "13:00"
    alerts_before_end: str = "20,5"
    notify_start: bool = True
    notify_end: bool = True
    gcal_reminder_min: int = 10
    spread: bool = True             # True = distribui até o prazo; False = adianta o máximo
    user_name: str = ""             # usado na saudação e nas mensagens

    def minutes_before_end(self) -> list[int]:
        return sorted({int(x) for x in str(self.alerts_before_end).split(",")
                       if x.strip().isdigit()}, reverse=True)


@dataclass
class PlanItem:
    date: str
    start: str
    end: str
    title: str
    kind: str                     # evento | rotina | tarefa | pausa
    ref_id: int | None = None
    done: bool = False
    id: int | None = None

    def dict(self):
        return asdict(self)


@dataclass
class Alert:
    key: str
    when: object                  # datetime
    message: str
    meta: dict = field(default_factory=dict)
