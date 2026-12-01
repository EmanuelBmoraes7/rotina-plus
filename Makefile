.DEFAULT_GOAL := help
PY ?= python
PG_URL ?= postgresql://rotina:rotina@localhost:5432/rotina

help: ## mostra os comandos
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n",$$1,$$2}'

install: ## instala dependências de desenvolvimento e o pre-commit
	$(PY) -m pip install -r requirements-dev.txt
	pre-commit install

dev: ## roda local com recarregamento automático (SQLite)
	uvicorn app.main:create_app --factory --reload

test: ## testes com SQLite
	$(PY) -m pytest

test-pg: ## testes com Postgres (PG_URL=...)
	DATABASE_URL=$(PG_URL) $(PY) -m pytest

lint: ## verifica estilo e erros
	ruff check .
	ruff format --check .

fmt: ## formata e corrige o que der automaticamente
	ruff check --fix .
	ruff format .

check: lint test ## tudo que o CI roda (menos Docker)

docker: ## sobe app + Postgres igual à produção
	docker compose up --build

secret: ## gera um SECRET_KEY
	@$(PY) -c "import secrets; print(secrets.token_urlsafe(32))"

.PHONY: help install dev test test-pg lint fmt check docker secret
