"""Validação das entradas da API (Pydantic). Tudo que entra no banco passa por aqui."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..core.models import Settings

HM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
DAYS = re.compile(r"[0-6](,[0-6]){0,6}")
MINUTES_LIST = re.compile(r"\d{1,3}(,\d{1,3})*")
MAX_TASK_MINUTES = 500 * 60
_DEFAULTS = Settings()


def _hm(v: str) -> str:
    if not isinstance(v, str) or not HM.fullmatch(v):
        raise ValueError("use HH:MM (00:00–23:59)")
    return v


def _hm_or_empty(v: str) -> str:
    return "" if v in (None, "") else _hm(v)


def _iso(v: str | None) -> str | None:
    """Aceita só AAAA-MM-DD e devolve sempre no formato canônico."""
    if v in (None, ""):
        return None
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}|\d{8}", v):
        raise ValueError("data inválida (use AAAA-MM-DD)")
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError("data inválida (use AAAA-MM-DD)") from None


def _required_iso(v: str) -> str:
    iso = _iso(v)
    if not iso:
        raise ValueError("data obrigatória (AAAA-MM-DD)")
    return iso


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    date: str
    start: str
    end: str  # 00:00 = até a meia-noite
    category: str = Field("evento", max_length=30)
    notes: str = Field("", max_length=500)

    @field_validator("start", "end")
    @classmethod
    def check_hm(cls, v: str) -> str:
        return _hm(v)

    @field_validator("date")
    @classmethod
    def check_date(cls, v: str) -> str:
        return _required_iso(v)

    @model_validator(mode="after")
    def check_order(self):
        if self.start == self.end:
            raise ValueError("início e fim iguais")
        if self.end < self.start and self.end != "00:00":
            raise ValueError("fim antes do início (para ir até a meia-noite use 00:00)")
        return self


class RoutineIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start: str
    end: str  # pode ser menor que o início: passa da meia-noite
    days: str = "0,1,2,3,4"
    active: bool = True

    @field_validator("start", "end")
    @classmethod
    def check_hm(cls, v: str) -> str:
        return _hm(v)

    @field_validator("days")
    @classmethod
    def check_days(cls, v: str) -> str:
        if not isinstance(v, str) or not DAYS.fullmatch(v):
            raise ValueError("dias como números de 0 (seg) a 6 (dom), separados por vírgula")
        return ",".join(sorted(set(v.split(","))))

    @model_validator(mode="after")
    def check_order(self):
        if self.start == self.end:
            raise ValueError("início e fim iguais")
        return self


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    total_minutes: int = Field(gt=0, le=MAX_TASK_MINUTES)
    deadline: str
    priority: int = Field(2, ge=1, le=3)
    min_block: int = Field(30, ge=5, le=600)
    max_block: int = Field(90, ge=5, le=600)
    max_per_day: int = Field(120, ge=5, le=1440)
    preferred: Literal["qualquer", "manha", "tarde", "noite"] = "qualquer"
    start_date: str | None = None

    @field_validator("deadline")
    @classmethod
    def check_deadline(cls, v: str) -> str:
        return _required_iso(v)

    @field_validator("start_date")
    @classmethod
    def check_start(cls, v: str | None) -> str | None:
        return _iso(v)

    @model_validator(mode="after")
    def check_coherence(self):
        if self.min_block > self.max_block:
            raise ValueError("bloco mínimo maior que o máximo")
        if self.min_block > self.max_per_day:
            raise ValueError("bloco mínimo maior que o limite por dia")
        if self.start_date and self.start_date > self.deadline:
            raise ValueError("'a partir de' depois do prazo")
        return self


class SettingsIn(BaseModel):
    """Campos ausentes ficam com os valores padrão do app (um PUT parcial não apaga nada)."""

    day_start: str = _DEFAULTS.day_start
    day_end: str = _DEFAULTS.day_end
    buffer_min: int = Field(_DEFAULTS.buffer_min, ge=0, le=120)
    max_focus_per_day: int = Field(_DEFAULTS.max_focus_per_day, ge=0, le=1440)
    lunch_start: str = _DEFAULTS.lunch_start
    lunch_end: str = _DEFAULTS.lunch_end
    alerts_before_end: str = Field(_DEFAULTS.alerts_before_end, max_length=40)
    notify_start: bool = _DEFAULTS.notify_start
    notify_end: bool = _DEFAULTS.notify_end
    gcal_reminder_min: int = Field(_DEFAULTS.gcal_reminder_min, ge=0, le=1440)
    spread: bool = _DEFAULTS.spread
    user_name: str = Field(_DEFAULTS.user_name, max_length=60)

    @field_validator("day_start", "day_end")
    @classmethod
    def check_day(cls, v: str) -> str:
        return _hm(v)

    @field_validator("lunch_start", "lunch_end")
    @classmethod
    def check_lunch(cls, v: str) -> str:
        return _hm_or_empty(v)

    @field_validator("alerts_before_end")
    @classmethod
    def check_alerts(cls, v: str) -> str:
        compact = re.sub(r"\s+", "", v or "")
        if compact and not MINUTES_LIST.fullmatch(compact):
            raise ValueError("minutos separados por vírgula, ex.: 20,5")
        return compact

    @model_validator(mode="after")
    def check_order(self):
        if self.day_end <= self.day_start:
            raise ValueError("o fim do dia precisa ser depois do começo")
        if bool(self.lunch_start) != bool(self.lunch_end):
            raise ValueError("informe início e fim do almoço (ou deixe os dois vazios)")
        if self.lunch_start and self.lunch_end <= self.lunch_start:
            raise ValueError("o fim do almoço precisa ser depois do início")
        return self


class ImportIn(BaseModel):
    text: str = Field(max_length=20_000)
    replace: bool = False
    generate: bool = True


class GenerateIn(BaseModel):
    end: str | None = None

    @field_validator("end")
    @classmethod
    def check_end(cls, v: str | None) -> str | None:
        return _iso(v)


class DoneIn(BaseModel):
    done: bool


class LoginIn(BaseModel):
    password: str = Field(max_length=200)
