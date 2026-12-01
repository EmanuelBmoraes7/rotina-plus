"""Validação das entradas da API (Pydantic)."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, field_validator

HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _hm(v: str) -> str:
    if not HM.match(v or ""):
        raise ValueError("use HH:MM")
    return v


def _iso_or_none(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    date.fromisoformat(v)
    return v


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    date: str
    start: str
    end: str
    category: str = "evento"
    notes: str = ""

    @field_validator("start", "end")
    @classmethod
    def check_hm(cls, v: str) -> str:
        return _hm(v)

    @field_validator("date")
    @classmethod
    def check_date(cls, v: str) -> str:
        if not _iso_or_none(v):
            raise ValueError("data obrigatória (AAAA-MM-DD)")
        return v


class RoutineIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start: str
    end: str
    days: str = "0,1,2,3,4"
    active: bool = True

    @field_validator("start", "end")
    @classmethod
    def check_hm(cls, v: str) -> str:
        return _hm(v)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    total_minutes: int = Field(gt=0)
    deadline: str
    priority: int = Field(2, ge=1, le=3)
    min_block: int = Field(30, gt=0)
    max_block: int = Field(90, gt=0)
    max_per_day: int = Field(120, gt=0)
    preferred: str = "qualquer"
    start_date: str | None = None

    @field_validator("deadline", "start_date")
    @classmethod
    def check_dates(cls, v: str | None) -> str | None:
        return _iso_or_none(v)


class SettingsIn(BaseModel):
    day_start: str = "07:00"
    day_end: str = "22:00"
    buffer_min: int = Field(10, ge=0)
    max_focus_per_day: int = Field(240, ge=0)
    lunch_start: str = ""
    lunch_end: str = ""
    alerts_before_end: str = "20,5"
    notify_start: bool = True
    notify_end: bool = True
    gcal_reminder_min: int = Field(10, ge=0)
    spread: bool = True
    user_name: str = Field("", max_length=60)

    @field_validator("day_start", "day_end")
    @classmethod
    def check_hm(cls, v: str) -> str:
        return _hm(v)


class ImportIn(BaseModel):
    text: str = Field(max_length=20_000)
    replace: bool = False
    generate: bool = True


class GenerateIn(BaseModel):
    end: str | None = None

    @field_validator("end")
    @classmethod
    def check_end(cls, v: str | None) -> str | None:
        return _iso_or_none(v)


class DoneIn(BaseModel):
    done: bool


class LoginIn(BaseModel):
    password: str = Field(max_length=200)
