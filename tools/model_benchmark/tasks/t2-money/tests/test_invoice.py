
import unittest
from decimal import Decimal

from billing.invoice import Invoice


class InvoiceTest(unittest.TestCase):
    def test_half_up_line(self):
        invoice = Invoice("0")
        invoice.add("0.125", 1)
        self.assertEqual(invoice.total(), Decimal("0.13"))

    def test_tax_half_up(self):
        invoice = Invoice("0.05")
        invoice.add("2.10", 1)
        self.assertEqual(invoice.tax(), Decimal("0.11"))
        self.assertEqual(invoice.total(), Decimal("2.21"))

    def test_many_small_lines(self):
        invoice = Invoice("0.2")
        for _ in range(10):
            invoice.add("0.1", 1)
        self.assertEqual(invoice.total(), Decimal("1.20"))

    def test_types(self):
        invoice = Invoice(Decimal("0.1"))
        invoice.add(3, 2)
        self.assertIsInstance(invoice.total(), Decimal)
        self.assertEqual(invoice.total(), Decimal("6.60"))
