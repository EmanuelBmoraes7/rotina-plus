# Como contribuir

## Ambiente

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install          # dependências + pre-commit
cp .env.example .env
make dev              # http://localhost:8000
```

Sem `make` (Windows): veja os comandos equivalentes dentro do `Makefile`.

## Antes de abrir um PR

```bash
make check            # ruff + pytest
make test-pg          # opcional: testes no Postgres
```

O CI roda lint, testes em SQLite **e** Postgres e o build do Docker. O Render só publica se tudo passar.

## Fluxo

1. Crie uma branch: `feat/nome-curto`, `fix/...`, `docs/...`
2. Commits no formato [Conventional Commits](https://www.conventionalcommits.org/pt-br/): `feat: ...`, `fix: ...`, `refactor: ...`
3. Abra o PR para a `main`; com o CI verde, faça o merge — o deploy é automático.
4. Mudou algo visível? Atualize o `CHANGELOG.md`.

Detalhes da organização do código em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
