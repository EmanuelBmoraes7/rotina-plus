"""Dependências do FastAPI: acesso ao estado montado pelo create_app."""

from __future__ import annotations

from fastapi import Request

from ..config import Config
from ..infra.notifier import Notifier
from .security import LoginLimiter


def get_config(request: Request) -> Config:
    return request.app.state.config


def get_notifier(request: Request) -> Notifier:
    return request.app.state.notifier


def get_limiter(request: Request) -> LoginLimiter:
    return request.app.state.login_limiter
