
"""Configuration loading."""

import json


def load_config(path):
    """Load a JSON config file and fill defaults."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data.setdefault("timeout", 30)
    return data
