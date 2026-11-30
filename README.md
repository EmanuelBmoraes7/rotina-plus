# ➕ Rotina+ — organize seu dia, do seu jeito

![CI](https://github.com/EmanuelBmoraes7/rotina-plus/actions/workflows/ci.yml/badge.svg)

Você cola os compromissos do mês e o app monta sua rotina **dia a dia, hora a hora**:

- **Eventos** (prova dia 10 às 19h) e **rotinas fixas** (estágio seg-sex 8h–14h) viram blocos fixos.
- **Tarefas com prazo** ("10h de estudo até 09/12") são **encaixadas automaticamente** nos horários livres,
  distribuídas até o prazo, respeitando prioridade, período preferido (manhã/tarde/noite), almoço,
  intervalos entre blocos e limite de foco por dia.
- Avisos no **WhatsApp**: no início, **"faltam 20 min"**, **"faltam 5 min"** e no fim (já dizendo a próxima atividade).
- **Calendário**: exporta `.ics` (com alarmes) e sincroniza com o **Google Agenda** (envia a rotina e importa seus compromissos).
- Interface pensada para celular: instale pelo navegador em **Adicionar à tela inicial**. Em **Ajustes** coloque o nome dela — aparece na saudação e nas mensagens do WhatsApp.
- Marque blocos como feitos ✔ — ao regerar, o app desconta o que já foi feito e reorganiza o resto.

## Rodar

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
Abra **http://localhost:8000** → aba **Adicionar** → cole seu mês → **Adicionar e gerar rotina**.

### Exemplo para colar
```
seg-sex 08:00-14:00 Estágio ATI
seg,qua,sex 19:00-22:00 Faculdade
ter,qui 06:30-07:15 Academia

03/12 15:00-16:30 Reunião do projeto
10/12 19:00-21:00 Prova de Redes
18/12 14:30-15:30 Dentista

tarefa: Estudar para prova de Redes | 10h | até 09/12 | alta
tarefa: Projeto de POO | 6h | até 20/12 | noite
tarefa: Ler artigo | 2h | até 05/12 | a partir de 02/12
```

| Tipo | Formato |
|---|---|
| Evento | `dd/mm HH:MM-HH:MM Título` (aceita `14h-15h30`, `às`) |
| Rotina | `seg-sex`, `seg,qua,sex`, `todo dia`, `dias úteis`, `fim de semana` + horário + título |
| Tarefa | `tarefa: Título \| 10h \| até dd/mm \| alta/média/baixa \| manhã/tarde/noite \| a partir de dd/mm` |

## WhatsApp (CallMeBot — grátis, uso pessoal)
1. Salve **+34 684 783 708** nos contatos.
2. Envie no WhatsApp: `I allow callmebot to send me messages`
3. Coloque a APIKEY recebida no `.env` com `WHATSAPP_PROVIDER=callmebot` e seu número (`+5563...`).
4. Clique em **📲 Testar WhatsApp**.

## Calendário
- **📥 .ics** → importe no Google Agenda/Apple/Outlook (inclui alarmes de início e de "faltam X min").
- **Google Agenda (sincronização direta)**, opcional:
  1. [Google Cloud Console](https://console.cloud.google.com/) → novo projeto → ative **Google Calendar API**.
  2. **Tela de consentimento OAuth** → Externo → adicione seu e-mail em *Usuários de teste*.
  3. **Credenciais** → *ID do cliente OAuth* → **App para computador** → baixe como `credentials.json` na raiz.
  4. `python -m app.gcal auth` (abre o navegador uma vez).
  5. Na tela: **📆 Google Agenda** envia a rotina (com cores por tipo e lembrete); **⬇️ Importar do Google**
     traz seus compromissos como eventos fixos. Reenviar substitui só os eventos criados pelo app.

## Como o planejador decide
1. Coloca eventos, rotinas e almoço (se não houver conflito).
2. Calcula as janelas livres entre *começo* e *fim do dia*, com intervalo de folga entre blocos.
3. Para cada janela, escolhe a tarefa por: período preferido → prioridade → prazo mais próximo → alternância.
4. Com **Distribuir** ligado, a cota diária de cada tarefa = restante ÷ dias até o prazo (com 1 dia de folga),
   recalculada todo dia. Se algo não couber, aparece um aviso dizendo quanto faltou.

## Docker
```bash
docker compose up -d --build
```

## Testes
```bash
pytest -q     # 20 testes: planejador, parser, alertas, .ics, API e Google (mock)
```

## O servidor precisa ficar ligado
Os avisos saem do servidor no horário. Deixe rodando no PC (`restart: unless-stopped`), num Raspberry Pi
ou numa VM gratuita (EC2 free tier / Oracle Cloud).

## API (docs em /docs)
`/api/import` · `/api/plan/generate` · `/api/plan?start=&end=` · `PATCH /api/plan/{id}` · CRUD em
`/api/events`, `/api/routines`, `/api/tasks` · `/api/settings` · `/calendar.ics` · `/api/gcal/push` · `/api/gcal/pull` · `/api/test`
