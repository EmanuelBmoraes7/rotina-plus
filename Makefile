.DEFAULT_GOAL := help
PY ?= python
PG_URL ?= postgresql://rotina:rotina@localhost:5432/rotina

help: ## mostra os comandos
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n",$$1,$$2}'

install: ## instala dependências (verificando hashes) e o pre-commit
	$(PY) -m pip install --require-hashes -r requirements-dev.txt
	$(PY) -m playwright install chromium firefox webkit
	pre-commit install

lock: ## atualiza os locks a partir de requirements*.in
	pip-compile -q --generate-hashes --allow-unsafe --strip-extras -o requirements.txt requirements.in
	pip-compile -q --generate-hashes --allow-unsafe --strip-extras -o requirements-dev.txt requirements-dev.in

dev: ## roda local com recarregamento automático (SQLite)
	uvicorn app.main:create_app --factory --reload

test: ## testes com SQLite + cobertura
	$(PY) -m pytest --cov=app --cov-branch --cov-report=term-missing --cov-fail-under=90

e2e: ## testes no Chrome, Firefox e Safari (WebKit)
	$(PY) -m pytest -m e2e --browser chromium --browser firefox --browser webkit

audit: ## procura vulnerabilidades nas dependências
	pip-audit -r requirements.txt --require-hashes --strict

test-pg: ## testes com Postgres (PG_URL=...)
	DATABASE_URL=$(PG_URL) $(PY) -m pytest

lint: ## verifica estilo e erros
	ruff check .
	ruff format --check .

fmt: ## formata e corrige o que der automaticamente
	ruff check --fix .
	ruff format .

check: lint test e2e audit ## tudo que o CI roda (menos Docker)

docker: ## sobe app + Postgres igual à produção
	docker compose up --build

secret: ## gera um SECRET_KEY
	@$(PY) -c "import secrets; print(secrets.token_urlsafe(32))"

.PHONY: help install lock dev test e2e audit test-pg lint fmt check docker secret
