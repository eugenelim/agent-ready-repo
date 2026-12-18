#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > timing/duration.py <<'BENCH_EOF'
import re


def parse_duration(text):
    total = 0
    for value, unit in re.findall(r"(\d+)([hms])", text):
        total += int(value) * {"h": 3600, "m": 60, "s": 1}[unit]
    return total
BENCH_EOF
