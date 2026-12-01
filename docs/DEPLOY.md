# 🚀 Deploy gratuito do Rotina+

Custo: **R$ 0/mês**. Tempo: ~20 minutos, uma vez só.

```mermaid
flowchart LR
    U[📱 Celular / PC] -->|HTTPS| R[Render<br/>Docker · FastAPI]
    R -->|SQL + TLS| N[(Neon<br/>Postgres)]
    R -->|avisos| W[CallMeBot<br/>WhatsApp]
    UR[UptimeRobot] -->|/healthz a cada 5 min| R
    GH[GitHub] -->|push → CI verde| R
```

| Peça | Serviço | Plano grátis | Por quê |
|---|---|---|---|
| App | **Render** (Docker) | 750 h/mês, HTTPS, deploy pelo Git | 1 serviço ligado 24/7 cabe nas 750 h |
| Banco | **Neon** Postgres | 1 GB, 100 CU-h/mês, não expira | Render grátis apaga o disco a cada deploy; o Postgres do Render expira em 30 dias |
| Manter acordado + monitorar | **UptimeRobot** | 50 monitores, checagem a cada 5 min | O Render grátis dorme após 15 min sem acesso — e dormindo não manda aviso |
| CI/CD | **GitHub Actions** | grátis em repo público | Lint + testes (SQLite e Postgres) + build Docker; o Render só publica com o CI verde |

> O agendador guarda o plano em memória e só consulta o banco quando algo muda (ou 1x por hora).
> O `/healthz` não toca no banco. Assim o Neon hiberna a maior parte do tempo e o plano grátis sobra.

---

## 1. Banco — Neon (5 min)

1. Crie a conta em **https://neon.com** (entra com o GitHub, sem cartão).
2. **New Project** → nome `rotina-plus` → Postgres 16+ → região **AWS US East 1 (N. Virginia)**.
3. Em **Connect**, marque **Connection pooling** e copie a connection string. Ela é assim:
   ```
   postgresql://neondb_owner:xxxx@ep-xxxx-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require
   ```
   As tabelas são criadas sozinhas na primeira vez que o app sobe.

## 2. App — Render (10 min)

1. Crie a conta em **https://render.com** com o GitHub.
   O Render às vezes pede um cartão só para verificação antifraude; o plano Free não cobra.
2. **New → Blueprint** → escolha o repositório `rotina-plus`. Ele lê o `render.yaml`.
3. Preencha as variáveis que o Render pedir:

   | Variável | Valor |
   |---|---|
   | `DATABASE_URL` | a connection string do Neon |
   | `APP_PASSWORD` | a senha que a Sophia vai usar para entrar (**mínimo 12 caracteres** — sem ela o app não sobe) |
   | `CALLMEBOT_PHONE` | número de WhatsApp que recebe os avisos, ex. `+5563999999999` |
   | `CALLMEBOT_APIKEY` | a chave do CallMeBot (passo 4) |
   | `GOOGLE_TOKEN_JSON` | deixe vazio (opcional, passo 6) |

   `SECRET_KEY` é gerado automaticamente.
4. **Apply**. Em ~3 min o app está em `https://rotina-plus.onrender.com` (ou nome parecido).

A partir daí: **todo push na `main` roda o CI; se passar, o Render publica sozinho.**

## 3. Manter acordado — UptimeRobot (3 min)

1. Conta grátis em **https://uptimerobot.com**.
2. **New monitor** → tipo **HTTP(s)** → URL `https://SEU-APP.onrender.com/healthz` → intervalo **5 minutes**.
3. Em *Alert contacts*, deixe seu e-mail: se o app cair, você fica sabendo.

## 4. WhatsApp — CallMeBot (2 min, no celular de quem recebe)

O CallMeBot manda mensagens **para o próprio número que fez a ativação**.
Então a ativação é feita no WhatsApp **da Sophia**:

1. Salvar o contato **+34 684 783 708**.
2. Mandar para ele: `I allow callmebot to send me messages`
3. O bot responde com a **APIKEY** → coloque em `CALLMEBOT_APIKEY` no Render (*Environment*) e salve.
4. No app: **Ajustes → Testar WhatsApp**.

## 5. Instalar no celular

Abrir o link no navegador → **Compartilhar → Adicionar à Tela de Início** (iPhone) ou
**⋮ → Instalar app** (Android) → abrir pelo ícone novo e **entrar com a senha uma única vez**.

> No iPhone, o app da tela inicial guarda o login separado do Safari — por isso o login
> deve ser feito **depois** de instalar, já dentro do app. Daí em diante não pede mais
> (a sessão dura 1 ano e se renova a cada uso).

## 6. Google Agenda (opcional)

1. Siga a configuração do `credentials.json` no README e rode **no seu PC**: `python -m app.infra.gcal auth`
2. Copie todo o conteúdo de `data/google_token.json` para a variável `GOOGLE_TOKEN_JSON` no Render.

Alternativa sem configurar nada: em **Ajustes**, copie a URL do calendário (já vem com um token
secreto) e assine em Google Agenda → *Outras agendas → Do URL*.

---

## Operação

| Tarefa | Como |
|---|---|
| Ver logs | Render → serviço → **Logs** |
| Backup | App → Ajustes → **Baixar backup** (JSON). O Neon também guarda histórico para restauração. |
| Atualizar | `git push` na `main` → CI → deploy automático |
| Voltar versão | Render → **Deploys** → *Rollback* |
| Trocar senha | Render → *Environment* → `APP_PASSWORD` → salvar. **Desloga todos os aparelhos.** |
| Sair de todos os aparelhos | App → Ajustes → **Sair de todos os aparelhos** (ou trocar a senha) |

## Limites do plano grátis (e o que acontece)

- **Render**: se o app passar 15 min sem acesso, dorme. O UptimeRobot evita isso. Após um deploy,
  o primeiro acesso pode levar ~1 min.
- **Neon**: se estourar 100 CU-h no mês, o banco pausa até o mês seguinte. Com o cache, o uso
  esperado fica bem abaixo disso. Acompanhe em Neon → *Usage*.
- **CallMeBot**: serviço gratuito de terceiros, para uso pessoal. Para algo comercial, use o provedor
  `twilio` (pago).
