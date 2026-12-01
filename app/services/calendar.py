"""Casos de uso de calendário: .ics e Google Agenda."""

from __future__ import annotations

from datetime import date, timedelta

from ..config import Config
from ..core.ics import build_ics
from ..infra import db, gcal
from .planning import end_of_month

HORIZON_DAYS = 120


def ics_feed(cfg: Config) -> str:
    today = cfg.now().date()
    items = db.plan_between((today - timedelta(days=7)).isoformat(), (today + timedelta(days=HORIZON_DAYS)).isoformat())
    return build_ics(items, cfg.tz, db.get_settings().minutes_before_end())


def push_to_google(cfg: Config) -> dict:
    service = gcal.get_service()
    today = cfg.now().date()
    items = db.plan_between(today.isoformat(), (today + timedelta(days=HORIZON_DAYS)).isoformat())
    google_ids = {e.id for e in db.list_("events") if e.category == "google"}
    items = [
        i for i in items if not (i.kind == "evento" and i.ref_id in google_ids)
    ]  # não duplica o que veio do Google
    end = date.fromisoformat(items[-1].date) if items else today
    return gcal.push_plan(service, items, cfg.tz, today, end, db.get_settings().gcal_reminder_min)


def pull_from_google(cfg: Config) -> dict:
    service = gcal.get_service()
    today = cfg.now().date()
    existing = {e.notes for e in db.list_("events") if e.category == "google"}
    new = [
        e
        for e in gcal.pull_events(service, cfg.tz, today, end_of_month(today) + timedelta(days=31))
        if e.notes not in existing
    ]
    for e in new:
        db.insert("events", e)
    return {"imported": len(new)}
