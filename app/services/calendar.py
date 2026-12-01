"""Casos de uso de calendário: .ics e Google Agenda."""

from __future__ import annotations

from datetime import timedelta

from ..config import Config
from ..core.ics import build_ics
from ..core.timeutil import end_of_month
from ..infra import db, gcal

HORIZON_DAYS = 120


def ics_feed(cfg: Config) -> str:
    today = cfg.now().date()
    items = db.plan_between((today - timedelta(days=7)).isoformat(), (today + timedelta(days=HORIZON_DAYS)).isoformat())
    return build_ics(items, cfg.tz, db.get_settings().minutes_before_end())


def push_to_google(cfg: Config) -> dict:
    """Substitui no Google tudo o que o app criou nos próximos 120 dias pelo plano atual."""
    service = gcal.get_service(cfg)
    today = cfg.now().date()
    end = today + timedelta(days=HORIZON_DAYS)
    items = db.plan_between(today.isoformat(), end.isoformat())
    google_ids = {e.id for e in db.list_("events") if e.category == "google"}
    items = [
        i for i in items if not (i.kind == "evento" and i.ref_id in google_ids)
    ]  # não devolve o que veio do Google
    return gcal.push_plan(service, items, cfg.tz, today, end, db.get_settings().gcal_reminder_min)


def pull_from_google(cfg: Config) -> dict:
    """Sincroniza os compromissos do Google no intervalo: novos entram, alterados são atualizados
    e os que sumiram de lá são removidos daqui."""
    service = gcal.get_service(cfg)
    today = cfg.now().date()
    end = end_of_month(today) + timedelta(days=31)
    remote = {e.notes: e for e in gcal.pull_events(service, cfg.tz, today, end)}
    local = {
        e.notes: e
        for e in db.list_("events")
        if e.category == "google" and today.isoformat() <= e.date <= end.isoformat()
    }

    imported = updated = removed = 0
    for gid, ev in remote.items():
        mine = local.get(gid)
        if mine is None:
            db.insert("events", ev)
            imported += 1
        elif (mine.title, mine.date, mine.start, mine.end) != (ev.title, ev.date, ev.start, ev.end):
            db.update("events", mine.id, ev)
            updated += 1
    for gid, mine in local.items():
        if gid not in remote:
            db.delete("events", mine.id)
            removed += 1
    return {"imported": imported, "updated": updated, "removed": removed}
