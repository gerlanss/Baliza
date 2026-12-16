# arquitetura:mapa-inicio
# Módulo: payments
# Responsabilidade: Use the public quote to assemble the charge.
# Entrada: payments/__init__.py
# Chamado por: —
# Pode chamar: orders
# Testes: tests/test_checkout.py
# Atenção: No external payments or access to order storage.
# arquitetura:mapa-fim

from .checkout import checkout

__all__ = ["checkout"]
