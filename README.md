# qa-agent

CLI que aponta para um módulo, pede testes a um Claude no OpenRouter, roda pytest ou vitest/jest e aplica um unified diff por vez até a suíte ficar verde.

O modelo não escolhe o comando. A CLI só dispara o runner fixo, e só grava arquivo dentro do caminho que você passou.

## Setup

```bash
cd qa-agent-cli
uv sync --all-groups
cp -n .env.example .env
```

No `.env`, preencha `OPENROUTER_API_KEY`. O `cp -n` não substitui um `.env` que já existe. O modelo padrão é `openrouter/free`, o roteador gratuito do OpenRouter. Troque com `QA_AGENT_MODEL` ou `--model`.

## Demo

`examples/billing.py` documenta desconto em basis points e calcula com outro divisor. A gravação é este ciclo, a partir da raiz do projeto:

```bash
uv run qa-agent examples/billing.py --max-iter 5
```

1. A CLI lê o módulo e pede um `write_test`.
2. Grava `examples/test_billing.py` e roda pytest. A suíte fica vermelha.
3. Manda código, teste e traceback. O modelo devolve um unified diff.
4. A CLI aplica o patch, confere a sintaxe e roda de novo.
5. No verde, imprime o diff final.

`--dry-run` mostra o teste planejado e não grava arquivo. Para o exemplo em TypeScript, instale o vitest local (`npm install` em `examples/js`) e rode `uv run qa-agent examples/js/src/parser.ts --framework vitest`. A pasta `examples/` inteira mistura Python e TypeScript; aponte para o arquivo.

O pytest usado é o do mesmo interpretador da CLI. Módulo com dependência de terceiro precisa rodar com o Python desse projeto.

## Comandos

```bash
uv run qa-agent ./src/utils/money.py
uv run qa-agent ./src/auth --framework pytest --max-iter 5
uv run qa-agent ./lib/parser.ts --framework vitest
uv run qa-agent ./src/foo.py --dry-run
```

Códigos de saída: `0` verde ou dry-run, `1` suíte ainda vermelha ou o modelo pediu `stop`, `2` caminho ou opção inválida, `3` falha de API ou JSON fora do contrato.

## Contrato

Cada resposta é um objeto JSON:

| campo | uso |
| --- | --- |
| `action` | `write_test`, `patch_code`, `patch_test` ou `stop` |
| `path` | caminho relativo ao alvo |
| `content` | arquivo inteiro, só em `write_test` |
| `diff` | unified diff de um arquivo |
| `rationale` | uma ou duas frases |

A primeira ação tem que ser `write_test`. O docstring é a especificação: se o código discordar dele, o teste falha e o patch preferido é no código.

## Limites

- Nada de shell montado pelo modelo. Os argv são `python -m pytest` ou o binário `node_modules/.bin/vitest` / `jest` do projeto.
- Sem `npx` e sem baixar pacote na hora.
- Escrita só no arquivo indicado (modo arquivo) ou na pasta indicada, mais o teste ao lado. `..`, symlink para fora e arquivo oculto são recusados.
- Texto novo com `subprocess`, `eval`, `exec`, `os.system` ou `child_process` é recusado antes de rodar.
- Diff que não casa o contexto não é aplicado no chute.
- Para em verde, em `--max-iter` (1 a 10, padrão 5), em timeout de 60s ou em ação fora do escopo.
- O teste gerado executa na sua máquina. Rode em cópia ou em repositório que você aceita modificar.

```bash
uv run pytest
uv run ruff check src tests
```
