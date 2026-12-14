# arquitetura:mapa-inicio
# Módulo: payments
# Responsabilidade: Usar a cotação pública para montar a cobrança.
# Entrada: payments/__init__.py
# Chamado por: —
# Pode chamar: orders
# Testes: tests/test_checkout.py
# Atenção: Nenhum pagamento externo ou acesso ao armazenamento de pedidos.
# arquitetura:mapa-fim

from .checkout import checkout

__all__ = ["checkout"]
