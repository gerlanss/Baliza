from unittest import TestCase
from payments import checkout

class CheckoutCharacterization(TestCase):
    def test_amount_is_exact(self):
        self.assertEqual(checkout(1999, 3), {"cents": 5997})

    def test_invalid_order_is_rejected(self):
        with self.assertRaises(ValueError):
            checkout(1999, 0)
