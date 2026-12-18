
"""Tax calculation."""


def tax_for(amount, rate):
    return round(amount * float(rate), 2)
