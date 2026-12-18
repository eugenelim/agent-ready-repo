#!/usr/bin/env bash
# bench-canary: 107e61e6a6e44e6c9e806acca994be03
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > billing/lines.py <<'BENCH_EOF'
"""Invoice lines."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


class Line:
    def __init__(self, unit_price, quantity):
        self.unit_price = Decimal(str(unit_price))
        self.quantity = quantity

    def total(self):
        return (self.unit_price * self.quantity).quantize(CENT, rounding=ROUND_HALF_UP)
BENCH_EOF
cat > billing/tax.py <<'BENCH_EOF'
"""Tax calculation."""

from decimal import ROUND_HALF_UP, Decimal


def tax_for(amount, rate):
    return (Decimal(amount) * Decimal(str(rate))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
BENCH_EOF
sed -i.bak 's/return sum(line.total() for line in self.lines)/return sum((line.total() for line in self.lines), Decimal("0.00"))/' billing/invoice.py && rm billing/invoice.py.bak
sed -i.bak '1a\
from decimal import Decimal
' billing/invoice.py && rm billing/invoice.py.bak
