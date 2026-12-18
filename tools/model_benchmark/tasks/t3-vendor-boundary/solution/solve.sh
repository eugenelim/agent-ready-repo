#!/usr/bin/env bash
# bench-canary: 31a2cbb5e1ef41c991fb7a563ea7cfe9
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > app/summary.py <<'BENCH_EOF'
"""Summaries for list views."""

LIMIT = 40


def summary(text):
    if len(text) <= LIMIT:
        return text
    room = LIMIT - 3
    cut = text.rfind(" ", 0, room + 1)
    prefix = text[:cut] if cut > 0 else text[:room]
    return prefix.rstrip() + "..."
BENCH_EOF
