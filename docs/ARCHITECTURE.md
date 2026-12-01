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
│   ├── timeutil.py      ÚNICA implementação de horário/data (entende "24:00")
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
│   ├── security.py      sessão, login, guard, headers, limites de requisição, logs sem segredos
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

## Regras de horário

- Horários são texto `HH:MM`. Um bloco que termina à meia-noite tem fim `24:00`.
- Atividades que passam da meia-noite viram **dois blocos** (até `24:00` e a partir de `00:00`).
  Os avisos tratam os dois como uma atividade só: "Agora" no começo do primeiro, "Faltam X" e
  "Fim" no fim do segundo.
- "Hoje" é sempre o dia **no fuso do servidor** (`TZ_NAME`); o navegador sincroniza o relógio por `/api/now`.

## Planejador

Ordem de escolha em cada horário livre: período preferido → **urgência** (prazo hoje/amanhã) →
prioridade → prazo mais próximo → alternância. Blocos já feitos são mantidos ao regerar e continuam
ocupando o horário e a cota do dia. O horizonte é limitado a 120 dias. As regras que nunca podem
falhar (sem sobreposição, dentro do dia, antes do prazo, foco diário, aviso quando não cabe) são
verificadas por testes de propriedade (Hypothesis) em `tests/unit/test_planner_properties.py`.

## Navegadores suportados

Chrome/Edge, Firefox e Safari (macOS e iOS), nas versões atuais. Regras para manter isso:
- campos com fonte de pelo menos 16px no celular (senão o iPhone dá zoom);
- `backdrop-filter` sempre com `-webkit-backdrop-filter`; altura de tela com `100vh` + `100dvh`;
- ícone da tela inicial do iPhone em PNG (`apple-touch-icon.png`);
- datas da API em ISO com milissegundos (3 casas), que todo `Date.parse` entende;
- nada de recurso novo sem conferir o suporte no Safari (caniuse.com).

## Modelo de segurança

| Ameaça | Defesa |
|---|---|
| Adivinhar a senha | Mínimo de 12 caracteres em produção; limite por IP (último item do `X-Forwarded-For`, escrito pelo proxy) **e** global |
| App sem senha por engano | Em produção (`RENDER`) o app não sobe sem `APP_PASSWORD` |
| Cookie roubado / aparelho perdido | "Sair de todos os aparelhos" (avança a época das sessões) ou trocar a senha |
| Link do calendário vazado | Token derivado da senha: trocar a senha revoga o link |
| XSS / clickjacking | Escape em todo HTML gerado, CSP `script-src 'self'`, `frame-ancestors 'none'` |
| CSRF | Cookie `SameSite=Lax` + API só JSON (sem CORS) |
| Corpo gigante / `Range` abusivo | Limite de 64 KB por requisição; header `Range` descartado |
| Segredos em log | `httpx` só loga avisos; query string removida do access log |
| Dependência vulnerável | Lock com hashes (`pip-compile`), `pip-audit` no CI, Dependabot |

## Fluxo de uma requisição

```mermaid
flowchart LR
    R[Requisição] --> L[RequestLimits<br/>64 KB, sem Range] --> S[SessionMiddleware] --> G[guard<br/>security.install] --> W[invalida cache<br/>se for escrita] --> RT[routes/*] --> SV[services/*] --> C[core/*]
    SV --> I[infra/*]
```

1. **Limites** recusam corpos grandes demais e descartam o header `Range`.
2. **Sessão** lê o cookie assinado.
3. **guard** libera rotas públicas, sessões válidas ou o `.ics` com token; senão 401 (API) ou redireciona ao `/login`. Também aplica os headers de segurança e renova a sessão 1x por dia.
4. Escritas bem-sucedidas em `/api/*` marcam o cache do agendador como sujo.
5. A rota valida a entrada (`schemas.py`) e chama um serviço; serviços chamam `core` e `infra`.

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
- Toda regra nova no `core` ganha teste em `tests/unit`; toda rota nova ganha teste em `tests/api`;
  fluxos de tela, em `tests/e2e` (Playwright), que rodam em Chromium, Firefox e WebKit (Safari). Bug corrigido = teste de regressão que falhava antes.
- Cobertura mínima de 90% (o CI falha abaixo disso).
- Dependências: edite `requirements*.in` e rode `make lock`; nunca edite os `.txt` à mão.
- Variável de ambiente nova: adicionar em `Config`, `Config.from_env`, `.env.example` e `render.yaml`.

## Como adicionar…

**…um campo de configuração do usuário:** `core/models.py:Settings` → `web/schemas.py:SettingsIn` → formulário em `templates/index.html` (`name="..."`). O resto é automático.

**…uma rota:** criar a função no arquivo certo em `web/routes/`; se for uma área nova, criar o arquivo e registrar o `router` em `main.py:ROUTERS`.

**…um provedor de WhatsApp:** classe com `send(text) -> bool` em `infra/notifier.py` e um `if` em `build_notifier`.
