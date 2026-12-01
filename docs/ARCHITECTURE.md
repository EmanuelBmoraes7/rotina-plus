# Arquitetura

O Rotina+ é um monólito pequeno em FastAPI, organizado em camadas com dependências
**só para dentro**: `web → services → core`, e `infra` é usada por `services`, `scheduler` e `web`.
O `core` não importa nada de banco, HTTP ou rede — é Python puro e testável isoladamente.

```
app/
├── __init__.py          versão
├── main.py              create_app(config) — monta tudo (fábrica)
├── config.py            Config: ÚNICO lugar que lê variáveis de ambiente
├── scheduler.py         AlertScheduler: laço de avisos + cache em memória
│
├── core/                regras de negócio puras (sem I/O)
│   ├── models.py        dataclasses: Event, Routine, Task, PlanItem, Settings, Alert
│   ├── planner.py       algoritmo que encaixa as tarefas nos horários livres
│   ├── parser.py        texto livre → eventos/rotinas/tarefas
│   ├── alerts.py        quais avisos disparar num instante
│   └── ics.py           geração do calendário .ics
│
├── infra/               mundo externo
│   ├── db.py            SQLAlchemy Core (SQLite local, Postgres em produção)
│   ├── notifier.py      WhatsApp: protocolo Notifier + CallMeBot/Twilio/Console
│   └── gcal.py          Google Agenda
│
├── services/            casos de uso (orquestram core + infra)
│   ├── planning.py      importar texto, gerar plano
│   └── calendar.py      feed .ics, enviar/trazer do Google
│
├── web/                 HTTP
│   ├── security.py      sessão, login, guard, headers, limite de tentativas
│   ├── schemas.py       validação Pydantic das entradas
│   ├── deps.py          acesso ao estado do app (config, notifier, limiter)
│   ├── routes/          um arquivo por área: pages, auth, items, plan, calendar, system
│   └── templates/       index.html, login.html (só estrutura)
│
└── static/              servido em /static (público)
    ├── css/             app.css, login.css
    ├── js/              app.js, login.js
    └── icon.svg
```

## Fluxo de uma requisição

```mermaid
flowchart LR
    R[Requisição] --> S[SessionMiddleware] --> G[guard<br/>security.install] --> W[invalida cache<br/>se for escrita] --> RT[routes/*] --> SV[services/*] --> C[core/*]
    SV --> I[infra/*]
```

1. **Sessão** lê o cookie assinado.
2. **guard** libera rotas públicas, sessões válidas ou o `.ics` com token; senão 401 (API) ou redireciona ao `/login`. Também aplica os headers de segurança e renova a sessão 1x por dia.
3. Escritas bem-sucedidas em `/api/*` marcam o cache do agendador como sujo.
4. A rota valida a entrada (`schemas.py`) e chama um serviço; serviços chamam `core` e `infra`.

## Decisões

| Decisão | Por quê |
|---|---|
| **Fábrica `create_app(Config)`** | Testes sobem apps isolados com a config que quiserem; nada roda no import. |
| **Config imutável e centralizada** | Uma lista única do que é configurável; nenhum `os.getenv` espalhado. |
| **`core` sem I/O** | O planejador é a parte mais complexa — testes rápidos e determinísticos. |
| **SQLAlchemy Core (sem ORM)** | Portável entre SQLite e Postgres, SQL explícito, pouco código. `metadata.create_all` basta enquanto o esquema for simples; ao precisar migrar colunas, adotar Alembic. |
| **Agendador no mesmo processo** | Um serviço só, grátis. O cache em memória deixa o Postgres hibernar. Exige 1 instância (não escalar horizontalmente sem mover o agendador). |
| **Sessão longa e deslizante** | Login só no primeiro acesso de cada aparelho. A sessão guarda uma impressão digital da senha: trocar a senha desloga todos. |
| **CSS/JS em arquivos, sem scripts inline** | Manutenção mais fácil e CSP `script-src 'self'`. |

## Convenções

- Python 3.12, `ruff` para lint e formatação (`make fmt`), linhas de até 120.
- Nomes de domínio em português (evento, rotina, tarefa); código e camadas em inglês.
- Toda regra nova no `core` ganha teste em `tests/unit`; toda rota nova ganha teste em `tests/api`.
- Variável de ambiente nova: adicionar em `Config`, `Config.from_env`, `.env.example` e `render.yaml`.

## Como adicionar…

**…um campo de configuração do usuário:** `core/models.py:Settings` → `web/schemas.py:SettingsIn` → formulário em `templates/index.html` (`name="..."`). O resto é automático.

**…uma rota:** criar a função no arquivo certo em `web/routes/`; se for uma área nova, criar o arquivo e registrar o `router` em `main.py:ROUTERS`.

**…um provedor de WhatsApp:** classe com `send(text) -> bool` em `infra/notifier.py` e um `if` em `build_notifier`.
