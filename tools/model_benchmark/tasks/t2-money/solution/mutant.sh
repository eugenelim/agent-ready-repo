#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > billing/lines.py <<'BENCH_EOF'
from decimal import Decimal


class Line:
    def __init__(self, unit_price, quantity):
        self.unit_price = Decimal(str(unit_price))
        self.quantity = quantity

    def total(self):
        return round(self.unit_price * self.quantity, 2)
BENCH_EOF
