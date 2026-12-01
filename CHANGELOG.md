# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e [SemVer](https://semver.org/lang/pt-BR/).

## [1.4.0] — 2026-12-01
Funciona e é testado em vários navegadores: Chrome/Edge, Firefox e Safari (Mac e iPhone).

### Adicionado
- Testes E2E rodando em Chromium, Firefox e WebKit (motor do Safari), em paralelo no CI.
- Teste em iPhone emulado: sem rolagem lateral e sem zoom ao tocar nos campos.
- Ícones PNG para a tela inicial do iPhone (180 px) e do Android (192/512 px).
### Corrigido
- iPhone dava zoom ao tocar nos campos (fonte < 16 px).
- Safari ignorava o ícone da tela inicial (era SVG).
- Trocar de aba sem internet falhava em silêncio; agora aparece "Sem conexão".
- Tocar em "Entrar" antes da página carregar recarregava a tela (botão só ativa com o script pronto).
- `/api/now` com 3 casas de milissegundo, formato lido por qualquer navegador.
- Prefixo `-webkit-` e altura `dvh` que faltavam para o Safari.

## [1.3.0] — 2026-12-01
Revisão completa com auditoria de segurança, revisão de código, auditoria de acessibilidade e
estratégia de testes. Cada bug encontrado ganhou um teste de regressão.

### Segurança
- Limite de tentativas de login por IP real (último item do `X-Forwarded-For`) e limite global.
- Produção não sobe sem `APP_PASSWORD` (mínimo 12 caracteres).
- Starlette atualizado (CVE-2025-62727); dependências travadas com hash e `pip-audit` no CI.
- Chave do CallMeBot e token do calendário não aparecem mais nos logs.
- Corpo de requisição limitado a 64 KB; header `Range` descartado.
- Token do calendário muda junto com a senha; "Sair de todos os aparelhos".
- Validação mais rígida (horários, datas canônicas, limites de tamanho, coerência das tarefas).
### Corrigido
- Rotina até 00:00 criava um bloco fantasma de 24 h; blocos até a meia-noite perdiam 1 minuto.
- Eventos que passam da meia-noite agora ocupam o dia seguinte; avisos não duplicam na virada.
- Regerar o plano ignorava blocos já feitos (sobreposição e foco diário estourado).
- Aviso podia ser enviado várias vezes se o banco falhasse; um erro bloqueava os outros avisos.
- Invalidação do cache do agendador podia se perder durante a recarga.
- "Começar do zero" com linha inválida apagava tudo; importação agora é atômica.
- Configurações inválidas (ex.: almoço "12h") quebravam a geração do plano.
- Parser aceitava "segredo" como segunda-feira e fim antes do início; "a partir de" caía no ano errado.
- Tarefa urgente agora passa na frente de tarefa de prioridade alta com prazo distante.
- Google: envio limpa todo o horizonte; importar atualiza e remove eventos alterados/cancelados.
- App usa o fuso do servidor, acompanha a virada do dia e mostra erros em vez de falhar em silêncio.
### Acessibilidade
- WCAG 2.1 AA sem violações no axe-core: contraste, rótulos, teclado, foco visível, títulos, `aria-live`.
### Testes
- 109 testes: propriedades do planejador (Hypothesis), regressões, WhatsApp, Google, agendador e
  E2E no navegador com auditoria de acessibilidade. Cobertura mínima de 90% no CI.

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
