
"""Invoices."""

from billing.lines import Line
from billing.tax import tax_for


class Invoice:
    def __init__(self, rate):
        self.rate = rate
        self.lines = []

    def add(self, unit_price, quantity):
        self.lines.append(Line(unit_price, quantity))

    def subtotal(self):
        return sum(line.total() for line in self.lines)

    def tax(self):
        return tax_for(self.subtotal(), self.rate)

    def total(self):
        return self.subtotal() + self.tax()
