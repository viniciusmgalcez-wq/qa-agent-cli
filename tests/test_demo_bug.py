import importlib.util
from pathlib import Path


def test_demo_discount_still_disagrees_with_the_docstring() -> None:
    """Trava o bug da gravação: 500 bps sobre R$ 100,00 deveria dar R$ 95,00.

    A implementação trata o desconto como percentual (divisor 100) e devolve
    um total negativo. Se este teste falhar, o exemplo da demo foi corrigido.
    """
    path = Path(__file__).parents[1] / "examples" / "billing.py"
    spec = importlib.util.spec_from_file_location("demo_billing", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.invoice_total([(10_000, 1)], discount_bps=500) == -40_000
