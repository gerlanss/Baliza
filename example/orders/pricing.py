def quote_order(cents: int, units: int) -> int:
    if cents < 0 or units <= 0:
        raise ValueError("pedido inválido")
    return cents * units
