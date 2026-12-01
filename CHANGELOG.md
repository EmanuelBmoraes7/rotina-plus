# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [SemVer](https://semver.org/lang/pt-BR/).

## [1.2.0] — 2026-12-01
### Adicionado
- Login só no primeiro acesso de cada aparelho: sessão de 1 ano (`SESSION_DAYS`), renovada com o uso.
- Trocar a senha desloga todos os aparelhos.
- `/login` redireciona direto para o app se já houver sessão.
- Makefile, pre-commit, `.editorconfig`, `docs/ARCHITECTURE.md`, `CONTRIBUTING.md`.
### Alterado
- Código reorganizado em camadas: `core`, `infra`, `services`, `web` (rotas por área) e `config.py`.
- App montado por fábrica: `uvicorn app.main:create_app --factory`.
- CSS e JS em arquivos próprios; CSP sem scripts inline.
- Testes com fixtures (`tests/unit`, `tests/api`), incluindo agendador e sessão.

## [1.1.0] — 2026-12-01
### Adicionado
- Deploy gratuito: Render (Docker) + Neon (Postgres) + UptimeRobot; `render.yaml`.
- Login por senha, `.ics` com token, backup em JSON, headers de segurança.
- CI com lint, testes em SQLite e Postgres e build do Docker; Dependabot.
- Nova tela de login.

## [1.0.0] — 2026-11-30
### Adicionado
- Planejador que encaixa tarefas nos horários livres, importação em texto, avisos no WhatsApp,
  exportação `.ics`, Google Agenda e interface PWA.
