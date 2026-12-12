# Exemplos

`billing.py` é o módulo da gravação. O docstring descreve desconto em basis points
(100 bps = 1%). A conta usa divisor 100, então 500 bps em R$ 100,00 não vira R$ 95,00.

Rode a partir da raiz do projeto, numa cópia se quiser preservar este arquivo:

```bash
uv run qa-agent examples/billing.py --max-iter 5
```

O fluxo esperado na gravação: a CLI escreve `examples/test_billing.py`, o pytest fica
vermelho, o patch corrige `billing.py` e a segunda execução fica verde. O diff final
aparece no terminal.

`examples/js` é o mesmo ciclo com vitest, depois de `npm install` dentro dessa pasta:

```bash
uv run qa-agent examples/js/src/parser.ts --framework vitest
```
