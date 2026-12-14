from orders import quote_order

def checkout(cents: int, units: int) -> dict:
    return {"cents": quote_order(cents, units)}
