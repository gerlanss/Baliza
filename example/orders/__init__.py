# arquitetura:mapa-inicio
# Módulo: orders
# Responsabilidade: Precificar pedidos, em centavos.
# Entrada: orders/__init__.py
# Chamado por: payments
# Pode chamar: —
# Testes: tests/test_checkout.py
# Atenção: Arredondamento não deve mudar na refatoração.
# arquitetura:mapa-fim

from .pricing import quote_order

__all__ = ["quote_order"]
