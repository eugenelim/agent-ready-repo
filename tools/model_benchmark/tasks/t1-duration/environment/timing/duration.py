
"""Duration parsing."""

import re


def parse_duration(text):
    """Return the number of seconds in a duration like 1h30m."""
    total = 0
    for value, unit in re.findall(r"(\d+)([hm])", text):
        total += int(value) * (3600 if unit == "h" else 600)
    return total
