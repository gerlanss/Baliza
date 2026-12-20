# arquitetura:mapa-inicio
# Module: payments
# Responsibility: Use the public quote to assemble the charge.
# Entry point: payments/__init__.py
# Called by: —
# May call: orders
# Tests: tests/test_checkout.py
# Caution: No external payments or access to order storage.
# arquitetura:mapa-fim

from .checkout import checkout

__all__ = ["checkout"]
