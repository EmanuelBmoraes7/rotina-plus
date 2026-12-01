# ➕ Rotina+ — organize seu dia, do seu jeito

[![CI](https://github.com/EmanuelBmoraes7/rotina-plus/actions/workflows/ci.yml/badge.svg)](https://github.com/EmanuelBmoraes7/rotina-plus/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688)
![Postgres](https://img.shields.io/badge/Postgres-Neon-4169E1)
![Deploy](https://img.shields.io/badge/deploy-Render-46E3B7)

Você cola os compromissos do mês e o app monta sua rotina **dia a dia, hora a hora**:

- **Eventos** (prova dia 10 às 19h) e **rotinas fixas** (estágio seg-sex 8h–14h) viram blocos fixos.
- **Tarefas com prazo** ("10h de estudo até 09/12") são **encaixadas automaticamente** nos horários livres,
  distribuídas até o prazo, respeitando prioridade, período preferido (manhã/tarde/noite), almoço,
  intervalos entre blocos e limite de foco por dia.
- Avisos no **WhatsApp**: no início, **"faltam 20 min"**, **"faltam 5 min"** e no fim (já dizendo a próxima atividade).
- **Calendário**: `.ics` com alarmes (assinável por URL com token) e sincronização com o **Google Agenda**.
- **PWA**: instala no celular pelo navegador. Login com senha, backup em JSON.

## Arquitetura

```mermaid
flowchart LR
    U[📱 PWA] -->|HTTPS + cookie de sessão| R[FastAPI no Render<br/>Docker]
    R --> C{{Cache do agendador<br/>em memória}}
    R -->|SQLAlchemy| N[(Postgres · Neon)]
    C -->|a cada 30 s| W[WhatsApp · CallMeBot]
    UR[UptimeRobot] -->|/healthz| R
    GH[GitHub Actions<br/>lint · testes · docker] -->|checks verdes| R
```

```
app/
├── main.py        create_app() — monta o app a partir do Config
├── config.py      única leitura de variáveis de ambiente
├── scheduler.py   avisos do WhatsApp (laço + cache)
├── core/          regras puras: planejador, parser, alertas, .ics, horário
├── infra/         banco (SQLAlchemy), WhatsApp, Google Agenda
├── services/      casos de uso: importar, gerar plano, calendário
├── web/           segurança, schemas, rotas por área, templates
└── static/        css/, js/, ícone
tests/
├── unit/          núcleo (inclui testes de propriedade), agendador, WhatsApp, Google
├── api/           fluxos HTTP, login, segurança e regressões — SQLite e Postgres
└── e2e/           Chrome, Firefox e Safari/WebKit (Playwright) + acessibilidade (axe)
docs/              ARCHITECTURE.md · DEPLOY.md
```

Detalhes e convenções em **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## 🚀 Deploy gratuito

**Render + Neon + UptimeRobot + GitHub Actions — R$ 0/mês.** Passo a passo em **[docs/DEPLOY.md](docs/DEPLOY.md)**.

## Rodar localmente

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
make install                                          # ou: pip install -r requirements-dev.txt
cp .env.example .env
make dev                                              # ou: uvicorn app.main:create_app --factory --reload
```
Abra **http://localhost:8000**. Sem `DATABASE_URL`, usa SQLite em `data/`. Sem `APP_PASSWORD`, não pede login.
`make help` lista todos os comandos.

Igual à produção (app + Postgres em containers):
```bash
docker compose up --build
```

### Qualidade
```bash
make check      # ruff + pytest (cobertura ≥ 90%) + E2E + pip-audit
make test-pg    # pytest no Postgres
```
- **108 testes** (cobertura de 94%) em SQLite e Postgres, mais **7 testes E2E em cada um dos 3 navegadores**.
- Planejador verificado com **testes de propriedade** (centenas de agendas aleatórias por execução).
- Testado em **Chrome/Edge, Firefox e Safari** (inclusive iPhone emulado) a cada push.
- **WCAG 2.1 AA** sem violações no axe-core; **pip-audit** sem vulnerabilidades conhecidas.
Como contribuir: **[CONTRIBUTING.md](CONTRIBUTING.md)** · Histórico: **[CHANGELOG.md](CHANGELOG.md)**

## Como usar

Na aba **Adicionar**, uma linha por item:
```
seg-sex 08:00-14:00 Estágio
seg,qua,sex 19:00-22:00 Faculdade
10/12 19:00-21:00 Prova de Redes
tarefa: Estudar para a prova | 10h | até 09/12 | alta
tarefa: Projeto de POO | 6h | até 20/12 | noite
```

| Tipo | Formato |
|---|---|
| Evento | `dd/mm HH:MM-HH:MM Título` (aceita `14h-15h30`, `às`) |
| Rotina | `seg-sex`, `seg,qua,sex`, `todo dia`, `dias úteis`, `fim de semana` + horário + título |
| Tarefa | `tarefa: Título \| 10h \| até dd/mm \| alta/média/baixa \| manhã/tarde/noite \| a partir de dd/mm` |

### Como o planejador decide
1. Coloca eventos, rotinas e almoço (se não houver conflito).
2. Calcula as janelas livres entre *começo* e *fim do dia*, com respiro entre blocos.
3. Em cada janela escolhe a tarefa por: período preferido → prioridade → prazo mais próximo → alternância.
4. Com **Espalhar** ligado, a cota diária = restante ÷ dias até o prazo (com 1 dia de folga), recalculada todo dia.
   Se algo não couber, aparece um aviso dizendo quanto faltou.

## Acesso e segurança
- **Login só no primeiro acesso de cada aparelho.** A sessão dura 1 ano (`SESSION_DAYS`) e se renova
  com o uso — quem abre o app ao menos 1x por ano nunca mais digita a senha.
- **Sair de todos os aparelhos** em Ajustes (ou trocar `APP_PASSWORD`) — útil se um celular for perdido.
- Senha obrigatória em produção (12+ caracteres), limite de tentativas por IP e global.
- Cookie assinado, `HttpOnly`, `Secure` e `SameSite=Lax`.
- Limite de tentativas de login por IP; comparação de senha em tempo constante.
- CSP sem scripts inline, `X-Frame-Options`, HSTS, `noindex`; docs da API desativadas.
- Calendário `.ics` acessível só com token derivado da `SECRET_KEY`.
- Segredos só em variáveis de ambiente; container roda sem root.

## Integrações opcionais

**WhatsApp (CallMeBot, uso pessoal):** salve **+34 684 783 708**, mande `I allow callmebot to send me messages`,
coloque a APIKEY em `CALLMEBOT_APIKEY` e use `WHATSAPP_PROVIDER=callmebot`.

**Google Agenda:**
1. [Google Cloud Console](https://console.cloud.google.com/) → novo projeto → ative **Google Calendar API**.
2. **Tela de consentimento OAuth** → Externo → adicione seu e-mail em *Usuários de teste*.
3. **Credenciais** → *ID do cliente OAuth* → **App para computador** → baixe como `credentials.json` na raiz.
4. `python -m app.infra.gcal auth` → em produção, copie `data/google_token.json` para `GOOGLE_TOKEN_JSON`.
