# diatres

**O dia zero planeja, o dia dois cuida, o dia três põe no ar.**
*Day zero plans, day two maintains, day three ships.*

[Português](#português) · [English](#english)

```mermaid
flowchart LR
  Z["diazero<br/>planejar"] --> D2["diadois<br/>entender e manter"]
  D2 --> A["/diatres:check<br/>pronto para ir ao ar?"]
  A --> B["/diatres:ci<br/>pipeline"]
  B --> C["/diatres:release<br/>versão, changelog, tag"]
  C --> D["/diatres:deploy<br/>publicar e verificar"]
  D -. deu errado .-> E["/diatres:rollback<br/>voltar"]
```

## Português

### O problema

O código funciona na sua máquina, mas ninguém sabe se ele está **pronto para ir ao ar**: o pipeline não roda os testes, a versão está diferente em dois arquivos, o `.env` foi para o git, o changelog nunca foi escrito e, se o deploy der errado, não há plano para voltar. O diatres cuida desse último trecho do caminho, sempre com evidência e pedindo sua confirmação antes de qualquer coisa que não dá para desfazer.

### Comandos

| Comando | O que faz |
|---|---|
| `/diatres:check` | Nota de 0 a 100 de prontidão para release: git limpo, testes, CI, `.env` no git, versão consistente, changelog, lockfile e licença. Só leitura |
| `/diatres:ci` | Cria ou melhora o pipeline (GitHub Actions ou GitLab) com os comandos reais do projeto, permissões mínimas, cache e `concurrency` |
| `/diatres:release` | Escolhe a próxima versão (semver) pelos commits, escreve o changelog, atualiza os arquivos de versão, faz o commit e a tag **locais**. Nunca faz push |
| `/diatres:deploy` | Escreve o `DEPLOY.md`, mostra cada comando, só executa com seu sim, verifica com health check e registra o histórico |
| `/diatres:rollback` | Acha a última versão boa, escolhe o jeito mais seguro de voltar, cuida do banco de dados e confere a recuperação |

Há também o subagente somente leitura `diatres:pipeline-reviewer`, que revisa arquivos de CI/CD e Dockerfiles procurando permissões demais, injeção de script, segredos expostos e ações sem versão fixa.

`release`, `deploy` e `rollback` só rodam quando **você** chama o comando: o Claude não os dispara sozinho.

### Instalação

```bash
claude plugin marketplace add lenivalestevao/diatres
claude plugin install diatres@diatres
```

Para testar a partir de um clone:

```bash
claude --plugin-dir ./diatres
```

### A nota de prontidão

Calculada por um script, não por opinião: a mesma pasta gera a mesma nota.

| Item | Peso |
|---|---|
| Árvore de trabalho limpa | 15 |
| Nenhum `.env` no controle de versão | 15 |
| Testes automatizados | 15 |
| Pipeline de CI | 15 |
| Versão única e válida (semver) nos manifestos | 10 |
| CHANGELOG | 10 |
| Branch `main` ou `master` | 5 |
| Lockfile de dependências | 5 |
| LICENSE | 5 |
| README | 5 |

Itens de código (testes, CI, lockfile) só contam quando há código. Com um `.env` no git, a nota fica no máximo em 59.

O script funciona sozinho, inclusive no CI:

```bash
python3 scripts/preflight.py check --root . --format md
python3 scripts/preflight.py check --root . --fail-under 80
python3 scripts/preflight.py bump --root .              # próxima versão, sem escrever
python3 scripts/preflight.py changelog --root .         # texto do changelog desde a última tag
```

A versão sugerida segue o semver pelos commits no estilo *Conventional Commits*: `feat` sobe o minor, `fix` sobe o patch e `!` ou `BREAKING CHANGE` sobe o major (na série 0.x, sobe o minor).

### Privacidade e segurança

- O script usa só a biblioteca padrão do Python, não acessa a rede e não executa o código do projeto. `check` e `changelog` só leem; `bump` só escreve com `--apply`.
- Nenhum comando faz `git push`, publica em registro de pacotes ou apaga tags. Quem publica é você.
- Deploy e rollback mostram cada comando antes, pedem confirmação por ambiente e nunca pedem, imprimem ou gravam valores de segredos. Só os **nomes** das variáveis entram no `DEPLOY.md`.
- Comandos contra o banco de dados real exigem um backup que você confirmou.
- O diatres **não prova** que o servidor está saudável: ele roda o health check que o `DEPLOY.md` define e diz o que não conseguiu verificar.

### diazero + diadois + diatres

| | diazero | diadois | diatres |
|---|---|---|---|
| Momento | Uma ideia | Um projeto existente | Código pronto para publicar |
| Pergunta | O que vamos construir? | Como está e o que falta? | Está pronto e como sobe? |
| Entrega | PROJECT, ARCHITECTURE, TASKS, CLAUDE | Nota de saúde, docs reais, backlog | Nota de prontidão, CI, release, DEPLOY.md |

Os três usam os mesmos arquivos (`TASKS.md`, `CLAUDE.md`), então funcionam em sequência.

## English

### The problem

The code works on your machine, but nobody knows if it is **ready to ship**: the pipeline does not run the tests, the version differs in two files, `.env` went into git, the changelog was never written and, if the deploy goes wrong, there is no plan to go back. diatres covers that last stretch, always with evidence and always asking before anything you cannot undo.

### Commands

| Command | What it does |
|---|---|
| `/diatres:check` | 0-100 release-readiness score: clean git, tests, CI, tracked `.env`, consistent version, changelog, lockfile and license. Read-only |
| `/diatres:ci` | Creates or improves the pipeline (GitHub Actions or GitLab) from the project's real commands, with least-privilege permissions, caching and `concurrency` |
| `/diatres:release` | Picks the next semver from the commits, writes the changelog, bumps version files, makes a **local** commit and tag. Never pushes |
| `/diatres:deploy` | Writes `DEPLOY.md`, previews every command, runs only after your yes, verifies with a health check and records history |
| `/diatres:rollback` | Finds the last good version, picks the safest way back, handles the database and verifies recovery |

It also ships the read-only `diatres:pipeline-reviewer` subagent, which reviews CI/CD files and Dockerfiles for excess permissions, script injection, exposed secrets and unpinned actions.

`release`, `deploy` and `rollback` run only when **you** invoke them: Claude does not trigger them on its own.

### Install

```bash
claude plugin marketplace add lenivalestevao/diatres
claude plugin install diatres@diatres
```

### Requirements

Claude Code and git. Python 3.8+ for the readiness score and version helpers (without it the commands read the files directly and report no score).

### Safety

The script is standard-library only, never uses the network and never runs project code. Nothing here pushes, publishes to a package registry or deletes tags. Deploy and rollback preview each command, ask for confirmation per environment and never ask for, print or store secret values. Database commands against a real database require a backup you confirmed. diatres does not prove the server is healthy; it runs the health check defined in `DEPLOY.md` and tells you what it could not verify.

### Development

```bash
python3 -m unittest discover -s tests
claude plugin validate .
```

## Licença / License

MIT © Leni Junior
