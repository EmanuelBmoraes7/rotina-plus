"""Fixtures compartilhadas.

Os testes de API sobem um app novo por teste com `create_app(Config(...))`, com banco limpo.
Se `DATABASE_URL` estiver definida (CI com Postgres), usam esse banco; senão, SQLite temporário.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.infra import db
from app.main import create_app

PASSWORD = "segredo-da-sophia"


@pytest.fixture
def make_config(tmp_path) -> Callable[..., Config]:
    def _make(**overrides) -> Config:
        base = dict(
            database_url=os.getenv("DATABASE_URL", ""),
            db_path=str(tmp_path / "test.db"),
            scheduler_enabled=False,
            whatsapp_provider="console",
            secret_key="chave-de-teste",
        )
        return Config(**(base | overrides))

    return _make


@pytest.fixture
def make_client(make_config) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def _make(**overrides) -> TestClient:
        app = create_app(make_config(**overrides))
        db.reset()
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    """App sem senha (uso local)."""
    return make_client()


@pytest.fixture
def secure_client(make_client) -> TestClient:
    """App com senha, ainda não logado."""
    return make_client(app_password=PASSWORD)


@pytest.fixture
def logged_client(secure_client) -> TestClient:
    assert secure_client.post("/api/login", json={"password": PASSWORD}).status_code == 200
    return secure_client
