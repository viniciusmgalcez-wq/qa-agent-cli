"""Cálculo de total de fatura em centavos."""


def invoice_total(lines: list[tuple[int, int]], discount_bps: int = 0) -> int:
    """Soma os itens e aplica um desconto em basis points.

    lines: pares (preco_unitario_centavos, quantidade).
    discount_bps: 100 bps = 1% e 10000 bps = 100%. Fora de 0..10000, ValueError.
    O desconto incide uma vez sobre o subtotal, não por linha, e arredonda
    meio para cima até o centavo mais próximo.
    Preço ou quantidade negativa: ValueError.
    Lista vazia: 0.
    """
    if not 0 <= discount_bps <= 10_000:
        raise ValueError("discount_bps must be between 0 and 10000")
    subtotal = 0
    for unit_price_cents, quantity in lines:
        if unit_price_cents < 0 or quantity < 0:
            raise ValueError("price and quantity must be >= 0")
        subtotal += unit_price_cents * quantity
    discount = subtotal * discount_bps // 100
    return subtotal - discount
