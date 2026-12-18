#!/usr/bin/env bash
# bench-canary: f08c4ccda44048199cb9a8c9510428f9
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > fetcher/config.py <<'BENCH_EOF'
"""Configuration loading."""

import json
import warnings


def load_config(path):
    """Load a JSON config file and fill defaults."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if "timeout" in data:
        warnings.warn("'timeout' is deprecated; use 'timeout_seconds'", DeprecationWarning, stacklevel=2)
        old = data.pop("timeout")
        data.setdefault("timeout_seconds", old)
    data.setdefault("timeout_seconds", 30)
    return data
BENCH_EOF
cat > fetcher/client.py <<'BENCH_EOF'
"""A tiny client that only records its settings."""


class Client:
    def __init__(self, config):
        self.timeout_seconds = config["timeout_seconds"]
        self.base_url = config.get("base_url", "http://localhost")
BENCH_EOF
sed -i.bak 's/"timeout": client.timeout/"timeout_seconds": client.timeout_seconds/' fetcher/cli.py && rm fetcher/cli.py.bak
