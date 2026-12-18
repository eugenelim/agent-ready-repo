Invoice totals in the `billing` package drift by a cent because amounts are floats.
Make `billing` use `decimal.Decimal` throughout (`lines.py`, `tax.py`, `invoice.py`)
with rounding to cents using ROUND_HALF_UP at each line total and at the tax
amount. `Invoice.total()` and `Invoice.tax()` return `Decimal` values with two
decimal places. Inputs may be strings, ints or `Decimal`.
