
"""Invoice lines."""


class Line:
    def __init__(self, unit_price, quantity):
        self.unit_price = float(unit_price)
        self.quantity = quantity

    def total(self):
        return round(self.unit_price * self.quantity, 2)
